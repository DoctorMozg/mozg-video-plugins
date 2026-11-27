"""The H3 price rule: requested seconds times the resolution rate, plus what the references add."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol

from falkit.estimate_core import (
    Fields,
    NoLengths,
    Quote,
    QuoteBuilder,
    ReferenceLengths,
    UnpriceableInputError,
    measured_seconds,
    plain,
    usd,
)
from falkit.models import Fact, Model, ModelDataError
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# The first, middle and last frame images of a request count toward its reference tokens.
FRAME_FIELDS = ("image_url", "middle_image_url", "end_image_url")
REFERENCE_IMAGES = "reference_image_urls"
REFERENCE_AUDIO = "reference_audio_urls"
# What each reference list is called when no price for it can be read from a model page.
UNPRICED_REFERENCES = {
    "reference_video_urls": "reference videos",
    REFERENCE_AUDIO: "reference audio",
    "reference_conditions": "reference_conditions",
}
TOKENS_PER_PRICE_UNIT = 1000
# The facts that name the two ways references are charged; a model of this rule has one of them.
BY_TOKENS = "reference_tokens_included"
BY_IMAGES = "reference_images_free"


class _References(Protocol):
    @property
    def label(self) -> str:
        """What the surcharge is called in the lines of a quote."""

    @property
    def unpriced(self) -> tuple[str, ...]:
        """The reference lists a request may not hold, since the model has no price for them."""

    def surcharge(self, fields: Fields, resolution: str, notes: QuoteBuilder) -> float:
        """What the references of a request add to its clip, with the lines that show how."""


class H3Rule:
    """Reads the H3 endpoints, H3 Max and plain H3; the clip is priced by the requested seconds."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._rate_facts = model.facts_under("usd_per_second.")
        self._rates = {resolution: fact.number() for resolution, fact in self._rate_facts.items()}
        self._default_resolution = model.fact("default_resolution")
        self._default_duration = model.fact("default_duration_seconds")
        self._shortest = model.fact("duration_min_seconds")
        self._longest = model.fact("duration_max_seconds")
        self._references = _references_of(model, NoLengths() if lengths is None else lengths)
        if self._default_resolution.text() not in self._rates:
            raise ModelDataError(
                f"the fact {self._default_resolution.id} names "
                f"{self._default_resolution.text()!r}, which has no rate"
            )
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._default_duration, self._shortest, self._longest):
            fact.number()
        if not self._shortest.number() <= self._default_duration.number() <= self._longest.number():
            raise ModelDataError(
                f"the default duration of {model.id} lies outside "
                f"{self._shortest.id} to {self._longest.id}"
            )

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        self._refuse_unpriced_references(fields)
        resolution = self._resolution(fields, notes)
        seconds = self._seconds(fields, notes)
        rate = self._rates[resolution]
        notes.use(self._rate_facts[resolution])
        clip = seconds * rate
        notes.line(f"{plain(seconds)} s x {usd(rate)} per second ({resolution}) = {usd(clip)}")
        surcharge = self._references.surcharge(fields, resolution, notes)
        if surcharge:
            label = self._references.label
            notes.line(f"clip {usd(clip)} + {label} {usd(surcharge)} = {usd(clip + surcharge)}")
        if present(fields, "target_audio_url"):
            notes.line(
                "target_audio_url: the model page states no charge for it, so none is counted"
            )
        return notes.build(clip + surcharge)

    def _refuse_unpriced_references(self, fields: Fields) -> None:
        for name in self._references.unpriced:
            if fields.items(name):
                LOG.warning("no H3 price for a request that holds %s", name)
                raise UnpriceableInputError(
                    f"{name} is set, but no price for {UNPRICED_REFERENCES[name]} can be read "
                    "from the model page, so the request cannot be priced"
                )

    def _resolution(self, fields: Fields, notes: QuoteBuilder) -> str:
        asked = fields.text("resolution")
        if asked is None:
            notes.use(self._default_resolution)
            notes.line(f"resolution {self._default_resolution.text()} (not given)")
            return self._default_resolution.text()
        if asked not in self._rates:
            LOG.warning("no H3 rate for the resolution %s", quoted(asked))
            raise UnpriceableInputError(
                f"resolution {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._rates)}"
            )
        return asked

    def _seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        asked = fields.value("duration")
        if asked is None:
            notes.use(self._default_duration)
            notes.line(f"duration {plain(self._default_duration.number())} s (not given)")
            return self._default_duration.number()
        shortest, longest = self._shortest.number(), self._longest.number()
        notes.use(self._shortest, self._longest)
        if not is_number(asked) or not shortest <= asked <= longest:
            LOG.warning("no H3 price for the duration %s", quoted(asked))
            raise UnpriceableInputError(
                f"duration must be a number of seconds from {plain(shortest)} to "
                f"{plain(longest)}, got {quoted(asked)}"
            )
        return asked


def present(fields: Fields, name: str) -> bool:
    found = fields.text(name)
    return found is not None and bool(found.strip())


def _references_of(model: Model, lengths: ReferenceLengths) -> _References:
    by_tokens = model.optional_fact(BY_TOKENS) is not None
    if by_tokens == (model.optional_fact(BY_IMAGES) is not None):
        raise ModelDataError(
            f"the model {model.id} must price its references one way, "
            f"by the fact {BY_TOKENS} or by the fact {BY_IMAGES}"
        )
    return TokenReferences(model, lengths) if by_tokens else FreeImages(model)


class TokenReferences:
    """H3 Max: reference images, frames and reference audio add tokens past the ones a request
    includes."""

    label = "reference tokens"
    # The page gives reference videos only as examples at 24 fps, not as a rule to count by.
    unpriced = ("reference_video_urls", "reference_conditions")

    def __init__(self, model: Model, lengths: ReferenceLengths) -> None:
        self._lengths = lengths
        self._included = model.fact(BY_TOKENS)
        self._token_price = model.fact("usd_per_1000_reference_tokens")
        self._image_tokens = model.fact("reference_image_tokens")
        self._by_shape = model.fact("reference_image_tokens_by_shape")
        self._measured = self._by_shape.numbers()
        self._frame_tokens = model.fact("frame_tokens")
        self._audio_rate = model.fact("reference_audio_tokens_per_second")
        self._audio_longest = model.fact("reference_audio_max_seconds")
        for fact in (
            self._included,
            self._token_price,
            self._image_tokens,
            self._frame_tokens,
            self._audio_rate,
            self._audio_longest,
        ):
            fact.number()

    def surcharge(self, fields: Fields, resolution: str, notes: QuoteBuilder) -> float:
        images = len(fields.items(REFERENCE_IMAGES))
        image_fact, per_image, how = self._per_image(fields.text("aspect_ratio"), resolution)
        frames = sum(1 for name in FRAME_FIELDS if present(fields, name))
        audio = self._audio_seconds(fields.items(REFERENCE_AUDIO))
        audio_tokens = 0.0 if audio is None else audio[0] * self._audio_rate.number()
        tokens = images * per_image + frames * self._frame_tokens.number() + audio_tokens
        over = max(0.0, tokens - self._included.number())
        # Frames alone stay inside the included tokens, so a first-frame request says nothing here.
        if not images and audio is None and not over:
            return 0.0
        notes.use(self._included, self._token_price, image_fact, self._frame_tokens)
        surcharge = over * self._token_price.number() / TOKENS_PER_PRICE_UNIT
        if images:
            notes.line(f"each reference image is counted at {plain(per_image)} tokens, {how}")
        if frames:
            notes.line(
                f"each frame image is counted at {plain(self._frame_tokens.number())} tokens, "
                "the 16:9 768P figure; the model page states no other output size"
            )
        if audio is not None:
            seconds, measured = audio
            notes.use(self._audio_rate)
            if not measured:
                notes.use(self._audio_longest)
            known = (
                "measured at upload"
                if measured
                else "its length is not known beforehand, so the combined limit is counted"
            )
            rate = plain(self._audio_rate.number())
            notes.line(
                f"reference audio: {plain(seconds)} s ({known}) x about {rate} tokens per second "
                f"= {plain(audio_tokens)} tokens"
            )
        notes.line(
            f"reference tokens: {plain(tokens)}, {plain(self._included.number())} included, "
            f"{plain(over)} over = {usd(surcharge)}"
        )
        return surcharge

    def _audio_seconds(self, clips: list[object]) -> tuple[float, bool] | None:
        """The seconds of all reference audio and whether they were measured; None for none."""
        if not clips:
            return None
        total = 0.0
        for clip in clips:
            seconds = (
                measured_seconds(self._lengths, clip, "reference audio")
                if isinstance(clip, str)
                else None
            )
            if seconds is None:
                return self._audio_longest.number(), False
            total += seconds
        return total, True

    def _per_image(self, aspect: str | None, resolution: str) -> tuple[Fact, float, str]:
        # Upload records hold no pixel size, so a picture is taken to have the shape of the clip.
        measured = None if aspect is None else self._measured.get(f"{aspect}/{resolution}")
        if measured is not None:
            return self._by_shape, measured, f"the figure measured for {aspect} at {resolution}"
        shape = f"{aspect or 'an unnamed aspect ratio'} at {resolution}"
        # Every measured shape came out above the square figure: the largest is the safe bound.
        largest = max(self._measured.values(), default=0.0)
        if largest > self._image_tokens.number():
            how = f"the largest figure measured for any shape; none for {shape} (UNTESTED)"
            return self._by_shape, largest, how
        how = f"the page's figure for a square image; none was measured for {shape} (UNTESTED)"
        return self._image_tokens, self._image_tokens.number(), how


class FreeImages:
    """Plain H3: reference images past the free ones cost a flat price each; frames cost nothing."""

    label = "reference images"
    unpriced = tuple(UNPRICED_REFERENCES)

    def __init__(self, model: Model) -> None:
        self._free = model.fact(BY_IMAGES)
        self._price = model.fact("usd_per_extra_reference_image")
        for fact in (self._free, self._price):
            fact.number()

    def surcharge(self, fields: Fields, resolution: str, notes: QuoteBuilder) -> float:
        images = len(fields.items(REFERENCE_IMAGES))
        if not images:
            return 0.0
        notes.use(self._free, self._price)
        extra = max(0, images - int(self._free.number()))
        surcharge = extra * self._price.number()
        notes.line(
            f"reference images: {images}, {plain(self._free.number())} free, "
            f"{extra} over x {usd(self._price.number())} = {usd(surcharge)}"
        )
        return surcharge
