"""Price rules of the post-production endpoints: per second of a video or sound, per block of
sound, per second generated. Each states what it cannot bound, and prices the dearer reading."""

from __future__ import annotations

import logging
import math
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

LOG = logging.getLogger(__name__)

_RATE_PREFIX = "usd_per_second."


def _input_seconds(
    fields: Fields, field: str, lengths: ReferenceLengths, notes: QuoteBuilder
) -> float:
    """The measured seconds of the input behind `field`; no limit is stated, so none is counted."""
    url = fields.text(field)
    if url is None:
        raise UnpriceableInputError(f"the request has no {field}, so its input has no length")
    seconds = measured_seconds(lengths, url, "input")
    if seconds is None:
        LOG.warning("no price: the length of the input at %s is not known", field)
        raise UnpriceableInputError(
            f"the length of the input at {field} is not known beforehand, and the vendor "
            "states no longest input to count instead"
        )
    notes.line(f"{field}: {plain(seconds)} s, measured")
    return seconds


class PerInputSecondRule:
    """Reads an endpoint billed per second of its input; the tier follows a size the request does
    not state, so the dearest tier is counted."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._field = model.fact("input_field")
        self._rates = model.facts_under(_RATE_PREFIX)
        self._field.text()
        if not self._rates:
            raise ModelDataError(f"the model {model.id} has no {_RATE_PREFIX}<tier> fact")
        for rate in self._rates.values():
            rate.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        seconds = _input_seconds(fields, self._field.text(), self._lengths, notes)
        tier, fact = max(self._rates.items(), key=lambda item: item[1].number())
        rate = fact.number()
        cost = seconds * rate
        notes.use(self._field, *self._rates.values())
        notes.line(
            f"{plain(seconds)} s x {usd(rate)} per second (the dearest tier, {tier}) = {usd(cost)}"
        )
        return notes.build(cost)


class PerOutputSecondRule:
    """Reads an endpoint billed per second generated, for each sample; a request that names no
    length counts at its default, or at the longest when the vendor states none."""

    def __init__(self, model: Model) -> None:
        self._rate = model.fact("usd_per_second")
        self._seconds_field = model.fact("seconds_field")
        self._shortest = model.fact("min_seconds")
        self._longest = model.fact("max_seconds")
        self._default = model.optional_fact("default_seconds")
        self._samples_field = model.optional_fact("samples_field")
        self._default_samples = model.optional_fact("default_samples")
        self._most_samples = model.optional_fact("max_samples")
        self._rate.number()
        self._seconds_field.text()
        if not self._shortest.number() <= self._longest.number():
            raise ModelDataError(
                f"the length window of {model.id} ends before it starts: "
                f"{self._shortest.id} is above {self._longest.id}"
            )
        if self._default is not None:
            self._default.number()
        if self._samples_field is not None:
            self._samples_field.text()
            for fact in (self._default_samples, self._most_samples):
                if fact is None:
                    raise ModelDataError(
                        f"the model {model.id} counts samples, so it needs default_samples "
                        "and max_samples"
                    )
                fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        seconds = self._seconds(fields, notes)
        samples = self._samples(fields, notes)
        cost = seconds * samples * self._rate.number()
        notes.use(self._rate)
        notes.line(
            f"{plain(seconds)} s x {samples} sample(s) x {usd(self._rate.number())} per second "
            f"= {usd(cost)}"
        )
        return notes.build(cost)

    def _seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        name = self._seconds_field.text()
        asked = fields.number(name)
        shortest, longest = self._shortest.number(), self._longest.number()
        if asked is None:
            fact = self._longest if self._default is None else self._default
            notes.use(fact)
            notes.line(f"{name} {plain(fact.number())} s (not given)")
            return fact.number()
        notes.use(self._shortest, self._longest)
        if not shortest <= asked <= longest:
            LOG.warning("no price for a length of %s s", plain(asked))
            raise UnpriceableInputError(
                f"{name} is {plain(asked)} s, and the endpoint takes {plain(shortest)} "
                f"to {plain(longest)} s"
            )
        return asked

    def _samples(self, fields: Fields, notes: QuoteBuilder) -> int:
        if self._samples_field is None:
            return 1
        name = self._samples_field.text()
        asked = fields.count(name)
        default, most = self._default_samples, self._most_samples
        if default is None or most is None:
            raise ModelDataError("a model that counts samples names its default and its most")
        notes.use(default, most)
        if asked is None:
            return round(default.number())
        if asked > most.number():
            raise UnpriceableInputError(
                f"{name} is {asked}, and the endpoint takes at most {plain(most.number())}"
            )
        return asked


class AudioBlocksRule:
    """Reads an endpoint billed per block of output sound, a started block whole, plus a price per
    block for each candidate after the first."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._field = model.fact("input_field")
        self._block = model.fact("block_seconds")
        self._price = model.fact("usd_per_block")
        self._extra = model.fact("usd_per_extra_candidate_block")
        self._candidates = model.fact("candidates_field")
        self._field.text()
        self._candidates.text()
        if self._block.number() <= 0:
            raise ModelDataError(f"the fact {self._block.id} must be above 0")
        self._price.number()
        self._extra.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        seconds = _input_seconds(fields, self._field.text(), self._lengths, notes)
        blocks = math.ceil(seconds / self._block.number())
        candidates = fields.count(self._candidates.text()) or 1
        each = self._price.number() + (candidates - 1) * self._extra.number()
        cost = blocks * each
        notes.use(self._field, self._block, self._price, self._extra)
        notes.line(
            f"{blocks} started block(s) of {plain(self._block.number())} s x {usd(each)} "
            f"({candidates} candidate(s)) = {usd(cost)}"
        )
        return notes.build(cost)


class UpscalerRule:
    """Reads the ByteDance video upscaler: the rate of the target size, doubled above 30 fps and
    again above 60, and ten times for the pro tier."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._field = model.fact("input_field")
        self._rates = model.facts_under(_RATE_PREFIX)
        self._default_resolution = model.fact("default_resolution")
        self._default_fps = model.fact("default_fps")
        self._factor_30 = model.fact("fps_factor_above_30")
        self._factor_60 = model.fact("fps_factor_above_60")
        self._pro = model.fact("pro_factor")
        self._scaled = model.fact("scale_ratio_resolution")
        self._field.text()
        for rate in self._rates.values():
            rate.number()
        for fact in (self._default_fps, self._factor_30, self._factor_60, self._pro):
            fact.number()
        for fact in (self._default_resolution, self._scaled):
            if fact.text() not in self._rates:
                raise ModelDataError(f"the fact {fact.id} names {fact.text()!r}, which has no rate")

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        seconds = _input_seconds(fields, self._field.text(), self._lengths, notes)
        resolution = self._resolution(fields, notes)
        rate = self._rates[resolution].number()
        notes.use(self._field, self._rates[resolution])
        factor = self._fps_factor(fields, notes)
        if fields.text("enhancement_tier") == "pro":
            notes.use(self._pro)
            factor *= self._pro.number()
        cost = seconds * rate * factor
        notes.line(
            f"{plain(seconds)} s x {usd(rate)} per second ({resolution}) x {plain(factor)} "
            f"= {usd(cost)}"
        )
        return notes.build(cost)

    def _resolution(self, fields: Fields, notes: QuoteBuilder) -> str:
        if fields.value("scale_ratio") is not None:
            notes.use(self._scaled)
            notes.line("scale_ratio is set, so the size is not known and the top size counts")
            return self._scaled.text()
        asked = fields.text("target_resolution")
        if asked is None:
            notes.use(self._default_resolution)
            return self._default_resolution.text()
        if asked not in self._rates:
            raise UnpriceableInputError(
                f"target_resolution {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._rates)}"
            )
        return asked

    def _fps_factor(self, fields: Fields, notes: QuoteBuilder) -> float:
        asked = fields.number("target_fps")
        fps = self._default_fps.number() if asked is None else asked
        if fps > 60:
            notes.use(self._factor_60)
            return self._factor_60.number()
        if fps > self._default_fps.number():
            notes.use(self._factor_30)
            return self._factor_30.number()
        return 1.0
