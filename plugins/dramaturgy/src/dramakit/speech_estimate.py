"""TIM-015: the seconds a narration line is estimated at fit its words at the pace of its voice."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.pacing import audio_tags, speaking_seconds
from dramakit.package import Package
from dramakit.profiles import VoiceProfile
from dramakit.speech_lines import VoicedLine, voiced_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, counted
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

# The estimate is written to one decimal place, so it may stand half of that off the true figure.
_ROUNDING_S = 0.05


@dataclass(frozen=True)
class _Estimated:
    """A voiced line with words and the seconds its package estimates for them."""

    voiced: VoicedLine
    seconds: float

    @property
    def words(self) -> int:
        return self.voiced.words


def estimate_pace(subject: Subject) -> list[Issue]:
    """TIM-015: each line whose written seconds imply a pace the voice was never measured at,
    faster than its fastest line or, for a line with no direction in its text, slower than its
    slowest.
    """
    voice = subject.voice
    band = _measured_band(voice)
    estimated = _estimated(subject.package)
    if not estimated:
        raise Unavailable("no narration line gives an estimate of its duration for its words")
    found = (_implausible(each, voice, band) for each in estimated)
    issues = [issue for issue in found if issue is not None]
    LOG.debug("%d of %d estimates leave the band of %s", len(issues), len(estimated), voice.ref)
    return issues


def _measured_band(voice: VoiceProfile) -> tuple[float, float]:
    try:
        return voice.tempo.band
    except ValueError as reason:
        raise Unavailable(
            f"the tempo {voice.tempo.id} of {voice.ref} gives no band of measured paces"
        ) from reason


def _estimated(package: Package) -> list[_Estimated]:
    return [
        _Estimated(each, each.line.est_duration_s)
        for each in voiced_lines(package)
        if each.line.est_duration_s is not None and each.line.est_duration_s > 0 and each.words > 0
    ]


def _implausible(each: _Estimated, voice: VoiceProfile, band: tuple[float, float]) -> Issue | None:
    low, high = band
    # Both ends are read in the line's favour: the written figure may be a rounding away.
    if each.words / (each.seconds + _ROUNDING_S) > high + EPSILON:
        return _issue(each, voice, too_fast=True)
    shortest = each.seconds - _ROUNDING_S
    slow = shortest > 0 and each.words / shortest < low - EPSILON
    # A direction such as a pause adds time of its own, which the slowest line does not tell.
    if slow and not audio_tags(each.voiced.text):
        return _issue(each, voice, too_fast=False)
    return None


def _issue(each: _Estimated, voice: VoiceProfile, *, too_fast: bool) -> Issue:
    voiced, words, tempo = each.voiced, each.words, voice.tempo.number
    low, high = voice.tempo.band
    side, limit, which = (
        ("faster than the", high, "fastest") if too_fast else ("slower than the", low, "slowest")
    )
    return Issue(
        f"narration[{voiced.index}].est_duration_s",
        f"The line {clipped(voiced.line.id, SHOWN_LIMIT)} is estimated at {each.seconds:g} s for "
        f"{counted(words, 'spoken word')}, a pace of {words / each.seconds:.2f} words per second, "
        f"{side} {limit:g} of the {which} line measured for {voice.ref}.",
        f"narration[{voiced.index}].est_duration_s is {each.seconds:g}; {voiced.path} holds "
        f"{counted(words, 'spoken word')}; {voice.tempo.id} of {voice.ref} runs from {low:g} to "
        f"{high:g} words per second",
        FixKind.MECHANICAL,
        f"Time the line from its words: {counted(words, 'word')} at {tempo:g} words per second "
        f"take {speaking_seconds(words, tempo):.1f} s, plus the silence the line asks for in "
        "a pause tag.",
    )
