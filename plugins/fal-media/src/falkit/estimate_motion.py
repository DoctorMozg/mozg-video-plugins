"""The Kling motion control price rule: the seconds of the reference video at the tier's rate."""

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

_LIMIT_PREFIX = "reference_max_seconds."


class MotionControlRule:
    """Reads a motion control endpoint; the output is counted as long as the reference video, and
    a reference of unknown length counts at the limit of its orientation, never below it."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._rate = model.fact("usd_per_second")
        self._factor = model.fact("output_seconds_per_reference_second")
        self._limits = model.facts_under(_LIMIT_PREFIX)
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate.number()
        if self._factor.number() <= 0:
            raise ModelDataError(f"the fact {self._factor.id} must be above 0")
        if not self._limits:
            raise ModelDataError(f"the model {model.id} has no {_LIMIT_PREFIX}<orientation> fact")
        for limit in self._limits.values():
            limit.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        orientation = self._orientation(fields)
        limit = self._limits[orientation]
        reference = self._reference_seconds(fields, orientation, notes)
        seconds = reference * self._factor.number()
        cost = seconds * self._rate.number()
        notes.use(self._rate, self._factor, limit)
        notes.line(
            f"{plain(seconds)} s x {usd(self._rate.number())} per second "
            f"(orientation {orientation}) = {usd(cost)}"
        )
        return notes.build(cost)

    def _orientation(self, fields: Fields) -> str:
        asked = fields.text("character_orientation")
        if asked is None:
            raise UnpriceableInputError(
                "character_orientation is missing, and the limit of the reference video, "
                f"and with it the price, follows it: {', '.join(self._limits)}"
            )
        if asked not in self._limits:
            LOG.warning("no motion control limit for the orientation %s", quoted(asked))
            raise UnpriceableInputError(
                f"character_orientation {quoted(asked)} has no price; the priced ones are "
                f"{', '.join(self._limits)}"
            )
        return asked

    def _reference_seconds(self, fields: Fields, orientation: str, notes: QuoteBuilder) -> float:
        longest = self._limits[orientation].number()
        video = fields.text("video_url")
        measured = (
            None if video is None else measured_seconds(self._lengths, video, "reference video")
        )
        if measured is None:
            notes.line(
                "the length of the reference video is not known beforehand, so the limit of "
                f"{plain(longest)} s for orientation {orientation} is counted"
            )
            return longest
        if measured > longest:
            LOG.warning("no motion control price for a reference of %s s", plain(measured))
            raise UnpriceableInputError(
                f"the reference video lasts {plain(measured)} s, and with orientation "
                f"{orientation} the model takes at most {plain(longest)} s"
            )
        notes.line(f"reference video: {plain(measured)} s, measured")
        return measured
