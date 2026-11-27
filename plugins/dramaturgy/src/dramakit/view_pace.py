"""The rows that turn words into seconds and bound a lip-sync clip, read for one package."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit import pacing
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import whole_below

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pace:
    """How fast the voice of the brief speaks: the pooled rate, and the slow end of its band."""

    voice: str
    rate_id: str
    pooled: float
    # None where the row is a single value and not a band.
    slow: float | None

    def seconds(self, words: int) -> float:
        return pacing.speaking_seconds(words, self.pooled)

    def slow_seconds(self, words: int) -> float | None:
        return None if self.slow is None else pacing.speaking_seconds(words, self.slow)

    def ratio(self, words: int, window_s: float) -> float:
        return pacing.slot_ratio(words, window_s, self.pooled)

    def slow_ratio(self, words: int, window_s: float) -> float | None:
        return None if self.slow is None else pacing.slot_ratio(words, window_s, self.slow)

    def seconds_cell(self, words: int) -> str:
        """`8.1 / 11.6`: the seconds at the pooled rate and at the slow end."""
        return pair(self.seconds(words), self.slow_seconds(words), 1)

    def ratio_cell(self, words: int, window_s: float | None) -> str:
        """`0.81 / 1.16`, or nothing where the line has no window to be divided by."""
        if window_s is None:
            return ""
        return pair(self.ratio(words, window_s), self.slow_ratio(words, window_s), 2)

    def sentence(self) -> str:
        slow = "" if self.slow is None else f", {self.slow:g} at the slow end of its band"
        return f"Rate {self.rate_id} of {self.voice}: {self.pooled:g} words per second{slow}."


@dataclass(frozen=True)
class LipSyncLimits:
    """What a generator takes as the voice of a lip-sync clip: its length, and how many words."""

    generator: str
    floor_s: float
    words_per_window: float
    rate_id: str

    def budget(self, window_s: float) -> int:
        """The words that fit a clip of `window_s` seconds, by the top of the band."""
        return whole_below(pacing.lipsync_words(self.words_per_window, window_s))

    def room(self, words: int, seconds: float, window_s: float) -> str:
        """Whether the words fit the clip and the voice is long enough for the endpoint."""
        budget = self.budget(window_s)
        fits = "OVER" if words > budget else "fits"
        long_enough = "UNDER" if seconds < self.floor_s else "fits"
        return (
            f"{words} of {budget} words, {fits}; "
            f"{seconds:.1f} s against the {self.floor_s:g} s minimum, {long_enough}"
        )

    def sentence(self) -> str:
        return (
            f"Lip-sync limits of {self.generator}: a voice of at least {self.floor_s:g} s "
            f"and at most {self.words_per_window:g} words per "
            f"{pacing.LIPSYNC_WINDOW_S:g} s ({self.rate_id})."
        )


def pace_of(subject: Subject) -> Pace:
    """The pace of the voice profile the brief names; Unavailable where it names none."""
    voice = subject.voice
    tempo = voice.tempo
    return Pace(voice.ref, tempo.id, tempo.number, tempo.low)


def limits_of(subject: Subject) -> LipSyncLimits:
    """The lip-sync limits of the generator the brief names; Unavailable where it names none."""
    generator = subject.generator
    words = generator.lipsync_words
    return LipSyncLimits(generator.ref, generator.audio_min_s, words.band[1], words.id)


def pace_or_reason(subject: Subject) -> Pace | Unavailable:
    """The pace of the voice, or why there is none; a view says it where it cannot show it."""
    try:
        return pace_of(subject)
    except Unavailable as unavailable:
        LOG.warning("no pace for the voice: %s", unavailable)
        return unavailable


def limits_or_reason(subject: Subject) -> LipSyncLimits | Unavailable:
    """The lip-sync limits of the generator, or why there are none."""
    try:
        return limits_of(subject)
    except Unavailable as unavailable:
        LOG.warning("no lip-sync limits for the generator: %s", unavailable)
        return unavailable


def pair(pooled: float, slow: float | None, digits: int) -> str:
    """`8.1 / 11.6`: a figure at the pooled rate and at the slow end, which some rows lack."""
    text = f"{pooled:.{digits}f}"
    return text if slow is None else f"{text} / {slow:.{digits}f}"
