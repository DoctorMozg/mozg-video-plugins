"""DLG-001 and DLG-002: how much the script says and how many characters say it."""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit import pacing
from dramakit.band import Band
from dramakit.families import FamilyParams
from dramakit.findings import FixKind, Issue
from dramakit.fountain import Script
from dramakit.rules import Mode
from dramakit.speech_dialogue import turns
from dramakit.subject import Subject, Unavailable
from dramakit.text import clipped, counted
from dramakit.tolerance import whole_above, whole_below, within

LOG = logging.getLogger(__name__)

# How much of a list of names a message shows.
_SHOWN_NAMES = 120


class _Reading(NamedTuple):
    """How fast the script speaks and the band its text mode holds it to."""

    words: int
    pace: float
    allowed: Band

    @property
    def inside(self) -> bool:
        return within(self.allowed, self.pace)

    @property
    def above(self) -> bool:
        return self.pace > self.allowed.high and not self.inside


def _reading(subject: Subject) -> _Reading | None:
    """The pace of the script against its band, or None for a piece ordered wordless."""
    brief = subject.brief
    if brief.is_wordless:
        LOG.debug("the piece is ordered wordless, so the speech band does not apply")
        return None
    allowed = subject.params.speech_band(brief.text_mode)
    words = sum(turn.words for turn in turns(subject.script))
    return _Reading(words, pacing.words_per_minute(words, _runtime(subject)), allowed)


def band(subject: Subject) -> list[Issue]:
    """DLG-001: one issue when the script speaks more or fewer words a minute than its band."""
    reading = _reading(subject)
    if reading is None:
        raise Unavailable("the brief orders a wordless piece, so no speech band applies")
    if reading.inside:
        return []
    brief = subject.brief
    params = subject.params
    words, pace, allowed = reading
    above = reading.above
    mode = brief.text_mode.value
    where = subject.script.where(0)
    return [
        Issue(
            where,
            f"The script speaks {pace:.1f} words per minute, {'above' if above else 'below'} "
            f"the {allowed.high if above else allowed.low:g} that the {mode} band of the "
            f"{brief.family} family allows",
            f"{where} holds {counted(words, 'spoken word')}; brief.runtime_s = {brief.runtime_s:g} "
            f"gives {pace:.1f} words per minute; brief.text_mode = {mode} allows {allowed} "
            f"in the {brief.family} family",
            FixKind.CREATIVE,
            _band_fix(params, allowed, pace, brief.runtime_s),
        )
    ]


def _band_fix(params: FamilyParams, allowed: Band, pace: float, runtime_s: float) -> str:
    """Words to cut or to add, and the text modes whose band holds the pace the script has."""
    if pace > allowed.high:
        words = whole_below(allowed.high * runtime_s / 60)
        fix = f"Cut the dialogue to {counted(words, 'word')} or fewer"
    else:
        words = whole_above(allowed.low * runtime_s / 60)
        fix = f"Add dialogue to reach {counted(words, 'word')} or more"
    fitting = _fitting_modes(params, pace)
    if fitting:
        fix += f", or declare {' or '.join(fitting)} as the text mode"
    return fix + "."


def _fitting_modes(params: FamilyParams, pace: float) -> list[str]:
    """The text modes of the family whose band holds this pace."""
    return [mode.value for mode, other in params.speech_bands.items() if within(other, pace)]


def band_cut(subject: Subject) -> int | None:
    """The words DLG-001 asks the script to be cut to when cutting is its only way out.
    None when it leaves the piece alone, or also offers a text mode that holds the pace.
    """
    if subject.brief.mode is Mode.FOOTAGE:
        return None
    reading = _reading(subject)
    if reading is None or not reading.above or _fitting_modes(subject.params, reading.pace):
        return None
    return whole_below(reading.allowed.high * subject.brief.runtime_s / 60)


def speakers_per_minute(subject: Subject) -> list[Issue]:
    """DLG-002: one issue when more characters speak than the runtime allows."""
    brief = subject.brief
    limit = subject.params.speaker_limits.at(_runtime(subject))
    names = _speakers(subject.script)
    if not names:
        raise Unavailable("no character of the script says a word, so no speakers can be counted")
    if len(names) <= limit:
        return []
    where = subject.script.where(0)
    listed = clipped(", ".join(names), _SHOWN_NAMES)
    return [
        Issue(
            where,
            f"{counted(len(names), 'character')} speak in a piece of {brief.runtime_s:g} s, "
            f"above the {limit} that the {brief.family} family allows at that length",
            f"{where} gives lines to {listed}; brief.runtime_s = {brief.runtime_s:g}; "
            f"the speaker limits of the {brief.family} family allow {limit}",
            FixKind.CREATIVE,
            f"Keep {counted(limit, 'speaking character')} at most: let the others answer without "
            "words, through the environment or a sound.",
        )
    ]


def _speakers(script: Script) -> list[str]:
    """The cue names of those who say at least one word, in the order the script brings them in."""
    voiced = {
        turn.speaker.casefold() for turn in turns(script) if turn.speaker is not None and turn.words
    }
    return [name for name in script.speakers if name.casefold() in voiced]


def _runtime(subject: Subject) -> float:
    runtime = subject.brief.runtime_s
    if runtime <= 0:
        raise Unavailable(
            f"the runtime of the brief is {runtime:g} s, so no pace can be worked out"
        )
    return runtime
