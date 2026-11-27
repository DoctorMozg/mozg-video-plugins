"""The Seedance 2.5 price rule: billed seconds times the ceiling rate of the resolution."""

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


class SeedanceRule:
    """Reads the three Seedance endpoints; the vendor rates are ceilings for 16:9 frames."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._rate_facts = model.facts_under("usd_per_second.")
        self._rates = {resolution: fact.number() for resolution, fact in self._rate_facts.items()}
        self._default = model.fact("default_resolution")
        self._draft = model.fact("draft_resolution")
        self._factor = model.fact("video_reference_factor")
        self._reference_seconds = model.fact("video_reference_seconds")
        self._auto_seconds = model.fact("auto_duration_seconds")
        for fact in (self._default, self._draft):
            if fact.text() not in self._rates:
                raise ModelDataError(f"the fact {fact.id} names {fact.text()!r}, which has no rate")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._factor, self._reference_seconds, self._auto_seconds):
            fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        resolution = self._resolution(fields, notes)
        seconds = self._seconds(fields, notes)
        self._check_bitrate(fields, notes)
        rate = self._rates[resolution]
        notes.use(self._rate_facts[resolution])
        factor, billed = 1.0, seconds
        videos = fields.items("video_urls")
        if videos:
            factor, billed = self._with_video_inputs(seconds, videos, notes)
        expected = billed * rate * factor
        times = f" x {plain(factor)}" if factor != 1.0 else ""
        notes.line(
            f"{plain(billed)} s x {usd(rate)} per second ({resolution}){times} = {usd(expected)}"
        )
        return notes.build(expected)

    def _resolution(self, fields: Fields, notes: QuoteBuilder) -> str:
        if fields.flag("draft"):
            notes.use(self._draft)
            notes.ask(
                "draft preview: the vendor states no price for it, so it is counted at the "
                f"{self._draft.text()} rate"
            )
            notes.line(f"draft preview: counted at the {self._draft.text()} rate")
            return self._draft.text()
        asked = fields.text("resolution")
        if asked is None:
            notes.use(self._default)
            notes.line(f"resolution {self._default.text()} (not given)")
            return self._default.text()
        if asked not in self._rates:
            LOG.warning("no Seedance rate for the resolution %s", quoted(asked))
            raise UnpriceableInputError(
                f"resolution {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._rates)}"
            )
        return asked

    def _seconds(self, fields: Fields, notes: QuoteBuilder) -> float:
        asked = fields.count("duration", word="auto")
        if asked is not None:
            return float(asked)
        notes.use(self._auto_seconds)
        notes.line(
            f"duration auto or not given: counted as {plain(self._auto_seconds.number())} s, "
            "the longest clip"
        )
        return self._auto_seconds.number()

    def _check_bitrate(self, fields: Fields, notes: QuoteBuilder) -> None:
        mode = fields.text("bitrate_mode")
        if mode not in (None, "standard"):
            notes.ask(
                f"bitrate_mode {quoted(mode)}: the vendor states no price for it, "
                "so it is counted at the standard rate"
            )

    def _with_video_inputs(
        self, seconds: float, videos: list[object], notes: QuoteBuilder
    ) -> tuple[float, float]:
        notes.use(self._factor)
        factor = self._factor.number()
        measured = self._measured(videos)
        if measured is None:
            notes.use(self._reference_seconds)
            added = self._reference_seconds.number()
            how = "their length is not known beforehand, so the limit is counted"
        else:
            added, how = measured, "their length was measured when they were uploaded"
        notes.line(
            f"video inputs: {plain(added)} s added for them ({how}), price x {plain(factor)}"
        )
        return factor, seconds + added

    def _measured(self, videos: list[object]) -> float | None:
        """The seconds of every reference video together; None when the length of one is unknown."""
        total = 0.0
        for video in videos:
            seconds = self._seconds_of(video)
            if seconds is None:
                return None
            total += seconds
        return total

    def _seconds_of(self, video: object) -> float | None:
        if not isinstance(video, str):
            return None
        return measured_seconds(self._lengths, video, "reference video")
