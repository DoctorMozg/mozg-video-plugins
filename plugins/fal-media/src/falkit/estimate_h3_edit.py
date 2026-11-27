"""The H3 Max edit price rules: an inserted scene by its generated seconds, an extension whole."""

from __future__ import annotations

import logging
from collections.abc import Mapping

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
from falkit.models import Model, ModelDataError
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

TOKENS_PER_PRICE_UNIT = 1000
# The extend outputs: the source with the new footage, or a short repeat of its end with it.
EXTENDED = "extended"
CONTINUATION = "continuation"


class _NewSeconds:
    """The rate of a resolution and the seconds of new footage a request asks for."""

    def __init__(self, model: Model) -> None:
        self._rate_facts = model.facts_under("usd_per_second.")
        self._rates = {resolution: fact.number() for resolution, fact in self._rate_facts.items()}
        self._default_resolution = model.fact("default_resolution")
        self._default_duration = model.fact("default_duration_seconds")
        self._shortest = model.fact("duration_min_seconds")
        self._longest = model.fact("duration_max_seconds")
        if self._default_resolution.text() not in self._rates:
            raise ModelDataError(
                f"the fact {self._default_resolution.id} names "
                f"{self._default_resolution.text()!r}, which has no rate"
            )
        if not self._shortest.number() <= self._default_duration.number() <= self._longest.number():
            raise ModelDataError(
                f"the default duration of {model.id} lies outside "
                f"{self._shortest.id} to {self._longest.id}"
            )

    def rate(self, fields: Fields, notes: QuoteBuilder) -> tuple[str, float]:
        asked = fields.text("resolution")
        if asked is None:
            notes.use(self._default_resolution)
            notes.line(f"resolution {self._default_resolution.text()} (not given)")
            asked = self._default_resolution.text()
        elif asked not in self._rates:
            LOG.warning("no H3 Max edit rate for the resolution %s", quoted(asked))
            raise UnpriceableInputError(
                f"resolution {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._rates)}"
            )
        notes.use(self._rate_facts[asked])
        return asked, self._rates[asked]

    def seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        asked = fields.value("duration")
        if asked is None:
            notes.use(self._default_duration)
            notes.line(f"duration {plain(self._default_duration.number())} s (not given)")
            return self._default_duration.number()
        shortest, longest = self._shortest.number(), self._longest.number()
        notes.use(self._shortest, self._longest)
        if not is_number(asked) or not shortest <= asked <= longest:
            LOG.warning("no H3 Max edit price for the duration %s", quoted(asked))
            raise UnpriceableInputError(
                f"duration must be a number of seconds from {plain(shortest)} to "
                f"{plain(longest)}, got {quoted(asked)}"
            )
        return float(asked)


def _refuse(fields: Fields, name: str, what: str) -> None:
    if fields.items(name):
        LOG.warning("no H3 Max edit price for a request that holds %s", name)
        raise UnpriceableInputError(
            f"{name} is set, but the model page states no price for {what}, so the request "
            "cannot be priced"
        )


class InsertRule:
    """Reads the insert endpoint: only the generated scene is billed, and reference images add
    tokens past the ones a request includes."""

    def __init__(self, model: Model) -> None:
        self._new = _NewSeconds(model)
        self._included = model.fact("reference_tokens_included")
        self._token_price = model.fact("usd_per_1000_reference_tokens")
        self._image_tokens = model.fact("reference_image_tokens")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._included, self._token_price, self._image_tokens):
            fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        _refuse(fields, "reference_video_urls", "reference videos")
        resolution, rate = self._new.rate(fields, notes)
        seconds = self._new.seconds(fields, notes)
        scene = seconds * rate
        notes.line(
            f"generated scene {plain(seconds)} s x {usd(rate)} per second ({resolution}) "
            f"= {usd(scene)}; the source around it is not billed"
        )
        surcharge = self._references(fields, notes)
        if surcharge:
            notes.line(
                f"scene {usd(scene)} + reference tokens {usd(surcharge)} = {usd(scene + surcharge)}"
            )
        return notes.build(scene + surcharge)

    def _references(self, fields: Fields, notes: QuoteBuilder) -> float:
        images = len(fields.items("reference_image_urls"))
        if not images:
            return 0.0
        notes.use(self._included, self._token_price, self._image_tokens)
        per_image = self._image_tokens.number()
        tokens = images * per_image
        over = max(0.0, tokens - self._included.number())
        surcharge = over * self._token_price.number() / TOKENS_PER_PRICE_UNIT
        notes.line(
            f"each reference image is counted at {plain(per_image)} tokens, a figure measured on "
            "reference-to-video and not on insert (UNTESTED for insert)"
        )
        notes.line(
            f"reference tokens: {images} images x {plain(per_image)}, "
            f"{plain(self._included.number())} included, {plain(over)} over = {usd(surcharge)}"
        )
        return surcharge


class ExtendRule:
    """Reads the extend endpoint; the vendor bills generated video without saying whether the
    source in an extended output counts, so the whole output is counted (UNTESTED)."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._new = _NewSeconds(model)
        self._default_output = model.fact("default_output")
        self._repeat = model.fact("continuation_repeat_seconds")
        self._source_shortest = model.fact("source_min_seconds")
        self._source_longest = model.fact("source_max_seconds")
        if self._default_output.text() not in (EXTENDED, CONTINUATION):
            raise ModelDataError(
                f"the fact {self._default_output.id} must name {EXTENDED} or {CONTINUATION}"
            )
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._repeat, self._source_shortest, self._source_longest):
            fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        _refuse(fields, "reference_audio_urls", "reference audio")
        resolution, rate = self._new.rate(fields, notes)
        added = self._new.seconds(fields, notes)
        kept = self._kept_seconds(fields, notes)
        seconds = kept + added
        cost = seconds * rate
        notes.line(
            f"{plain(kept)} s kept + {plain(added)} s new = {plain(seconds)} s x {usd(rate)} "
            f"per second ({resolution}) = {usd(cost)}"
        )
        return notes.build(cost)

    def _kept_seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        output = fields.text("output")
        if output is None:
            notes.use(self._default_output)
            output = self._default_output.text()
        if output == CONTINUATION:
            notes.use(self._repeat)
            notes.line(
                f"output {CONTINUATION}: the new footage after a {plain(self._repeat.number())} s "
                "repeat of the source's end"
            )
            return self._repeat.number()
        if output != EXTENDED:
            LOG.warning("no H3 Max extend price for the output %s", quoted(output))
            raise UnpriceableInputError(
                f"output {quoted(output)} has no price; the priced ones are "
                f"{EXTENDED} and {CONTINUATION}"
            )
        notes.line(f"output {EXTENDED}: the source and the new footage are counted together")
        return self._source_seconds(fields, notes)

    def _source_seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        video = fields.text("video_url")
        measured = None if video is None else measured_seconds(self._lengths, video, "source video")
        longest = self._source_longest.number()
        if measured is None:
            notes.use(self._source_longest)
            notes.line(
                "the length of the source video is not known beforehand, so the limit of "
                f"{plain(longest)} s is counted"
            )
            return longest
        shortest = self._source_shortest.number()
        notes.use(self._source_shortest, self._source_longest)
        if not shortest <= measured <= longest:
            LOG.warning("no H3 Max extend price for a source of %s s", plain(measured))
            raise UnpriceableInputError(
                f"the source video lasts {plain(measured)} s, and the model takes "
                f"{plain(shortest)} to {plain(longest)} s"
            )
        notes.line(f"source video: {plain(measured)} s, measured")
        return measured
