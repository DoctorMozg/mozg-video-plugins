"""How closely a file's sound follows the vocal or voice line it was given; display only.

The peak of the envelopes' correlation over a lag search of one second either way.
"""

from __future__ import annotations

import logging
import math
import operator
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.audio_envelope import ENVELOPE_HZ, Envelope
from falkit.estimate_render import JsonObject
from falkit.validate import require_whole

LOG = logging.getLogger(__name__)

MAX_LAG_S = 1.0
# UNTESTED: under this the two sounds share too little to show a lag. A low peak above it is
# still chance: unrelated synthetic syllables peaked at 0.29 (median, 6 s, 200 pairs, 2026-11-05).
READ_FLOOR = 0.1
# A lag that leaves less than this of the two sounds side by side says too little to compare.
MIN_OVERLAP_S = 0.5
_PEAK_DIGITS = 3
_LAG_DIGITS = 2
# A window this quiet against full scale is silence; both sounds flat cannot be correlated.
_FLAT = 1e-9


@dataclass(frozen=True)
class Lagged:
    """The best lag in steps of the series, positive when the follower comes late, and its peak."""

    lag: int
    peak: float


def correlation(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Pearson's r of two series of one length; None where either one does not move."""
    count = len(first)
    if count != len(second) or count < 2:
        raise ValueError(f"two series of one length of 2 or more, got {count} and {len(second)}")
    mean_a, mean_b = math.fsum(first) / count, math.fsum(second) / count
    spread_a = math.fsum((value - mean_a) ** 2 for value in first)
    spread_b = math.fsum((value - mean_b) ** 2 for value in second)
    if spread_a <= _FLAT or spread_b <= _FLAT:
        return None
    shared = math.fsum(map(operator.mul, first, second)) - count * mean_a * mean_b
    return max(-1.0, min(1.0, shared / math.sqrt(spread_a * spread_b)))


def best_lag(
    leader: Sequence[float], follower: Sequence[float], max_lag: int, min_overlap: int
) -> Lagged | None:
    """The lag of the follower against the leader at which the two correlate best.

    At lag L the follower's step t + L is set against the leader's step t. A tie goes to the
    smaller lag. None when no lag leaves `min_overlap` steps that both move.
    """
    require_whole(max_lag, "max_lag")
    require_whole(min_overlap, "min_overlap", least=2)
    best: Lagged | None = None
    for lag in sorted(range(-max_lag, max_lag + 1), key=abs):
        first = leader[max(0, -lag) : len(follower) - lag]
        second = follower[max(0, lag) : max(0, lag) + len(first)]
        if len(first) < min_overlap or len(second) != len(first):
            continue
        found = correlation(first, second)
        if found is not None and (best is None or found > best.peak):
            best = Lagged(lag, found)
    return best


@dataclass(frozen=True)
class AudioFollow:
    """The reading of `audio_follow` as the metrics file and the ledger keep it."""

    readable: bool
    peak: float | None = None
    lag_s: float | None = None

    def as_document(self) -> JsonObject:
        found: JsonObject = {"readable": self.readable}
        if self.readable:
            found.update(peak=self.peak, lag_s=self.lag_s)
        return found


def audio_follow(given: Envelope, heard: Envelope) -> AudioFollow:
    """How the file's sound (`heard`) follows the sound it was given; a low peak cannot tell."""
    steps = round(MAX_LAG_S * ENVELOPE_HZ)
    found = best_lag(given.values, heard.values, steps, round(MIN_OVERLAP_S * ENVELOPE_HZ))
    if found is None or found.peak < READ_FLOOR:
        LOG.info("audio-follow cannot tell: %s", "no lag" if found is None else found.peak)
        return AudioFollow(False)
    lag_s = round(found.lag / ENVELOPE_HZ, _LAG_DIGITS)
    LOG.info("audio-follow peak %.3f at %+.2f s", found.peak, lag_s)
    return AudioFollow(True, round(found.peak, _PEAK_DIGITS), lag_s)
