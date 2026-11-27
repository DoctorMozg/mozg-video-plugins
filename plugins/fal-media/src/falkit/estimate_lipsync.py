"""The lip-sync price rule: a started minute of the longer of the video and the voice."""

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
from falkit.models import Model

LOG = logging.getLogger(__name__)

SECONDS_PER_MINUTE = 60
# The inputs whose lengths the price stands on, with the word a message names each by.
INPUTS: tuple[tuple[str, str], ...] = (("video_url", "video"), ("audio_url", "voice"))


class LipSyncRule:
    """Reads a lip-sync endpoint; the vendor states a rate per minute and neither rounding nor
    which input the minutes follow, so the longer input is counted to the end of its minute."""

    def __init__(self, model: Model, lengths: ReferenceLengths | None = None) -> None:
        self._lengths = NoLengths() if lengths is None else lengths
        self._rate_fact = model.fact("usd_per_minute")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._rate_fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        video, voice = (self._seconds(fields, key, what) for key, what in INPUTS)
        longer = max(video, voice)
        minutes = math.ceil(longer / SECONDS_PER_MINUTE)
        rate = self._rate_fact.number()
        notes.use(self._rate_fact)
        expected = minutes * rate
        notes.line(
            f"video {plain(video)} s, voice {plain(voice)} s: the longer, {plain(longer)} s, "
            f"counts as {minutes} started {'minute' if minutes == 1 else 'minutes'} x "
            f"{usd(rate)} = {usd(expected)}"
        )
        return notes.build(expected)

    def _seconds(self, fields: Fields, key: str, what: str) -> float:
        url = fields.text(key)
        if url is None:
            raise UnpriceableInputError(f"the request has no {key}, so the {what} has no length")
        seconds = measured_seconds(self._lengths, url, what)
        if seconds is None:
            # The vendor states no longest input, so there is no limit to count instead.
            LOG.warning("no lip-sync price: the length of the %s %s is not known", what, url)
            raise UnpriceableInputError(
                f"the length of the {what} at {key} is not known beforehand, and the vendor "
                f"states no longest {what} to count instead"
            )
        return seconds
