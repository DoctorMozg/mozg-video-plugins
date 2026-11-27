"""DLG-003: a phrase or a line that the script says again word for word."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Script
from dramakit.speech_dialogue import turns
from dramakit.speech_words import sentences, tokens
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, counted, folded

LOG = logging.getLogger(__name__)

# UNTESTED heuristics, set against three produced English screenplays of about 300 s: a phrase of
# this many words said in two sentences, or a whole line of 2 to 4 words said three times.
_PHRASE_WORDS = 5
_LINE_MIN_WORDS = 2
_LINE_MAX_WORDS = 4
_LINE_SAYINGS = 3

# How many places of a saying a message names.
_SHOWN_PLACES = 4

_PHRASE_CONDITION = f"a phrase of {_PHRASE_WORDS} words or more said in two sentences is flagged"
_LINE_CONDITION = (
    f"a line of {_LINE_MIN_WORDS} to {_LINE_MAX_WORDS} words said {_LINE_SAYINGS} times is flagged"
)
_FIX = "Keep the first saying and change each repeat so that it adds something new, or cut it."


@dataclass(frozen=True)
class _Sentence:
    """A sentence as written, as compared, and the file line of the dialogue block it is in."""

    written: tuple[str, ...]
    compared: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class _Run:
    """Words of a sentence from `start` to `end` that the earliest sentence `source` has as well."""

    start: int
    end: int
    source: int


@dataclass
class _Saying:
    """Words said more than once, what they are called, and the file lines of every saying."""

    noun: str
    condition: str
    written: str
    lines: list[int] = field(default_factory=list)


def repeated_ngrams(subject: Subject) -> list[Issue]:
    """DLG-003: one issue for each phrase or line of the script that is said again."""
    said = _sentences(subject.script)
    if not said:
        raise Unavailable("the script has no spoken sentence to look for repeats in")
    sayings = [*_repeated_phrases(said), *_repeated_lines(said)]
    LOG.debug("%s sentences scanned, %s repeated", len(said), len(sayings))
    # The second saying is where the decision falls, so the findings follow it through the script.
    sayings.sort(key=lambda saying: saying.lines[1])
    return [_issue(subject.script, saying) for saying in sayings]


def _sentences(script: Script) -> list[_Sentence]:
    found: list[_Sentence] = []
    for turn in turns(script):
        for text in sentences(turn.text):
            written = tokens(text)
            found.append(_Sentence(written, tuple(folded(word) for word in written), turn.line))
    return found


def _repeated_phrases(said: list[_Sentence]) -> list[_Saying]:
    """Each run of five words or more that an earlier sentence has as well, with its lines."""
    index: dict[tuple[str, ...], set[int]] = {}
    found: dict[tuple[str, ...], _Saying] = {}
    for number, sentence in enumerate(said):
        for run in _runs(sentence, index):
            phrase = sentence.compared[run.start : run.end]
            if phrase not in found:
                written = " ".join(sentence.written[run.start : run.end])
                first = said[run.source].line
                found[phrase] = _Saying("phrase", _PHRASE_CONDITION, written, [first])
            found[phrase].lines.append(sentence.line)
        for at in range(len(sentence.compared) - _PHRASE_WORDS + 1):
            window = sentence.compared[at : at + _PHRASE_WORDS]
            index.setdefault(window, set()).add(number)
    return list(found.values())


def _runs(sentence: _Sentence, index: dict[tuple[str, ...], set[int]]) -> list[_Run]:
    """The stretches of a sentence whose windows of five words all sit in one earlier sentence."""
    words = sentence.compared
    runs: list[_Run] = []
    start = 0
    common: set[int] = set()
    for at in range(len(words) - _PHRASE_WORDS + 1):
        sources = index.get(words[at : at + _PHRASE_WORDS], set())
        if common & sources:
            common &= sources
            continue
        if common:
            runs.append(_Run(start, at - 1 + _PHRASE_WORDS, min(common)))
        start, common = at, set(sources)
    if common:
        runs.append(_Run(start, len(words), min(common)))
    return runs


def _repeated_lines(said: list[_Sentence]) -> list[_Saying]:
    """Each whole sentence of two to four words that the script says three times or more."""
    found: dict[tuple[str, ...], _Saying] = {}
    for sentence in said:
        if _LINE_MIN_WORDS <= len(sentence.compared) <= _LINE_MAX_WORDS:
            written = " ".join(sentence.written)
            found.setdefault(
                sentence.compared, _Saying("line", _LINE_CONDITION, written)
            ).lines.append(sentence.line)
    return [saying for saying in found.values() if len(saying.lines) >= _LINE_SAYINGS]


def _issue(script: Script, saying: _Saying) -> Issue:
    shown = clipped(saying.written, SHOWN_LIMIT)
    places = ", ".join(script.where(line) for line in saying.lines[:_SHOWN_PLACES])
    if (more := len(saying.lines) - _SHOWN_PLACES) > 0:
        places += f" and {more} more"
    return Issue(
        script.where(saying.lines[1]),
        f'The {saying.noun} "{shown}" is said {counted(len(saying.lines), "time")} word for word',
        f'"{shown}" at {places}; {saying.condition}',
        FixKind.CREATIVE,
        _FIX,
    )
