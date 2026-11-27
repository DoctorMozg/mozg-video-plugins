"""The H3 Max Recast price rule: the seconds of the source video at the rate of the resolution."""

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

LOG = logging.getLogger(__name__)


class RecastRule:
    """Reads the recast endpoint; the vendor bills the output video, as long as the source."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._rate_facts = model.facts_under("usd_per_second.")
        self._rates = {resolution: fact.number() for resolution, fact in self._rate_facts.items()}
        self._default_resolution = model.fact("default_resolution")
        self._factor = model.fact("output_seconds_per_source_second")
        self._shortest = model.fact("source_min_seconds")
        self._longest = model.fact("source_max_seconds")
        if self._default_resolution.text() not in self._rates:
            raise ModelDataError(
                f"the fact {self._default_resolution.id} names "
                f"{self._default_resolution.text()!r}, which has no rate"
            )
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._factor, self._shortest, self._longest):
            fact.number()
        if self._factor.number() <= 0:
            raise ModelDataError(f"the fact {self._factor.id} must be above 0")
        if not self._shortest.number() <= self._longest.number():
            raise ModelDataError(
                f"the source window of {model.id} ends before it starts: "
                f"{self._shortest.id} is above {self._longest.id}"
            )

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        resolution = self._resolution(fields, notes)
        source = self._source_seconds(fields, notes)
        seconds = source * self._factor.number()
        notes.use(self._factor, self._rate_facts[resolution])
        rate = self._rates[resolution]
        cost = seconds * rate
        notes.line(f"{plain(seconds)} s x {usd(rate)} per second ({resolution}) = {usd(cost)}")
        return notes.build(cost)

    def _resolution(self, fields: Fields, notes: QuoteBuilder) -> str:
        asked = fields.text("resolution")
        if asked is None:
            notes.use(self._default_resolution)
            notes.line(f"resolution {self._default_resolution.text()} (not given)")
            return self._default_resolution.text()
        if asked not in self._rates:
            LOG.warning("no recast rate for the resolution %s", quoted(asked))
            raise UnpriceableInputError(
                f"resolution {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._rates)}"
            )
        return asked

    def _source_seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        video = fields.text("video_url")
        measured = None if video is None else measured_seconds(self._lengths, video, "source video")
        if measured is None:
            notes.use(self._longest)
            notes.line(
                "the length of the source video is not known beforehand, so the limit of "
                f"{plain(self._longest.number())} s is counted"
            )
            return self._longest.number()
        shortest, longest = self._shortest.number(), self._longest.number()
        notes.use(self._shortest, self._longest)
        if not shortest <= measured <= longest:
            LOG.warning("no recast price for a source of %s s", plain(measured))
            raise UnpriceableInputError(
                f"the source video lasts {plain(measured)} s, and the model takes "
                f"{plain(shortest)} to {plain(longest)} s"
            )
        notes.line(f"source video: {plain(measured)} s, measured")
        return measured
