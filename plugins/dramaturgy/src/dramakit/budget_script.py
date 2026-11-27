"""The word count of the script against the runtime, at the screenplay rate of words a minute."""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit.band import Band
from dramakit.budget_beats import words_by_beat
from dramakit.budget_common import num, runtime_of, seconds
from dramakit.findings import FixKind, Issue
from dramakit.rates import Rate
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted
from dramakit.tolerance import whole_above, whole_below

LOG = logging.getLogger(__name__)

# A script with speech may run at the pace of any of these; the band takes in all of them.
_SPEECH_RATES = ("script.produced_shorts", "script.fixtures_300s")
_WORDLESS_RATE = "script.wordless_feature"
# The wordless rate is one film and has no band, so it borrows the spread of the produced shorts.
_SPREAD_RATE = "script.produced_shorts"


class _Pace(NamedTuple):
    """The words a minute that a script may run at, what that is called and where it is from."""

    band: Band
    name: str
    source: str


def script_length(subject: Subject) -> list[Issue]:
    """The script holds as many words as screenplays do for the runtime, rounded inward."""
    runtime = runtime_of(subject)
    pace = _pace(subject)
    words = subject.script.body_words
    fewest = whole_above(pace.band.low * runtime / 60)
    most = whole_below(pace.band.high * runtime / 60)
    if words < fewest:
        advice = _advice_for_few(words, fewest, pace)
    elif words > most:
        advice = _advice_for_many(subject, words, most, pace)
    else:
        return []
    return [
        Issue(
            "script.words",
            f"The script has {counted(words, 'word')} in {seconds(runtime)}, "
            f"{words * 60 / runtime:.0f} a minute; {pace.name} hold {_shown(pace.band.low)} to "
            f"{_shown(pace.band.high)} a minute, which is {fewest} to {most} words at this runtime",
            f"the script body holds {words} words, the file {subject.script.words} "
            f"(script.words); brief.runtime_s {num(runtime)} at {_shown(pace.band.low)} to "
            f"{_shown(pace.band.high)} words a minute ({pace.source}) allows {fewest} to {most}",
            FixKind.CREATIVE,
            advice,
        )
    ]


def _pace(subject: Subject) -> _Pace:
    if subject.brief.is_wordless:
        return _wordless_pace(subject)
    bands = [_band_of(_rate(subject, rate_id)) for rate_id in _SPEECH_RATES]
    band = Band(min(each.low for each in bands), max(each.high for each in bands))
    return _Pace(band, "screenplays", " and ".join(_SPEECH_RATES))


def _wordless_pace(subject: Subject) -> _Pace:
    typical = _value_of(_rate(subject, _WORDLESS_RATE))
    spread = _rate(subject, _SPREAD_RATE)
    middle, band = _value_of(spread), _band_of(spread)
    LOG.debug("budget.script_length: the brief is wordless, so %s sets the pace", _WORDLESS_RATE)
    wordless = Band(typical * band.low / middle, typical * band.high / middle)
    source = f"{_WORDLESS_RATE} {num(typical)}, widened as {_SPREAD_RATE} is"
    return _Pace(wordless, "wordless screenplays", source)


def _rate(subject: Subject, rate_id: str) -> Rate:
    try:
        return subject.catalog.rates.get(rate_id)
    except ValueError as error:
        raise Unavailable(f"the rates carry no {rate_id}") from error


def _band_of(rate: Rate) -> Band:
    try:
        low, high = rate.band
    except ValueError as error:
        raise Unavailable(str(error)) from error
    return Band(low, high)


def _value_of(rate: Rate) -> float:
    try:
        return rate.number
    except ValueError as error:
        raise Unavailable(str(error)) from error


def _shown(per_minute: float) -> str:
    return num(round(per_minute, 1))


def _advice_for_many(subject: Subject, words: int, most: int, pace: _Pace) -> str:
    longer = whole_above(words * 60 / pace.band.high)
    where = _overrun_beat(subject, pace, words - most)
    return (
        f"Cut {counted(words - most, 'word')} to reach {most} or fewer, {where}"
        f"or lengthen the piece to {seconds(longer)} or more."
    )


def _overrun_beat(subject: Subject, pace: _Pace, to_cut: int) -> str:
    """Names the beat when it alone is over its share by the whole cut, else says nothing."""
    counted_beats = words_by_beat(subject)
    if counted_beats is None:
        return ""
    over = []
    for beat, held in counted_beats:
        fits = whole_below(pace.band.high * (beat.end_s - beat.start_s) / 60)
        if held > fits:
            over.append((beat, held, fits))
    if len(over) != 1 or over[0][1] - over[0][2] < to_cut:
        return ""
    beat, held, fits = over[0]
    return (
        f"all of them from beat {beat.id}, which has {counted(held, 'word')} for its "
        f"{seconds(beat.end_s - beat.start_s)} where about {fits} fit; "
    )


def _advice_for_few(words: int, fewest: int, pace: _Pace) -> str:
    shorter = whole_below(words * 60 / pace.band.low)
    advice = f"Add at least {counted(fewest - words, 'word')}"
    if shorter >= 1:
        advice += f", or shorten the piece to {seconds(shorter)} or less"
    return advice + "."
