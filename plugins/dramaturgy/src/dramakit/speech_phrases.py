"""DLG-004: a line made only of stock words, which tells the audience nothing new."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Script
from dramakit.speech_dialogue import Turn, turns
from dramakit.speech_stock import kind_of
from dramakit.speech_words import sentences
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped

LOG = logging.getLogger(__name__)

_FIX = "Cut the line, or put into it a name, an object or a fact that the story needs."


def empty_phrases(subject: Subject) -> list[Issue]:
    """DLG-004: one issue for each dialogue block in which every sentence is a stock line."""
    blocks = turns(subject.script)
    if not blocks:
        raise Unavailable("the script has no dialogue block to read for stock lines")
    issues = [_issue(subject.script, turn, kinds) for turn in blocks if (kinds := _kinds(turn))]
    LOG.debug("%s of the dialogue blocks are made of stock lines only", len(issues))
    return issues


def _kinds(turn: Turn) -> list[str]:
    """The kinds of stock line in a block when all its sentences are stock, else nothing."""
    found: list[str] = []
    for sentence in sentences(turn.text):
        kind = kind_of(sentence)
        if kind is None:
            return []
        if kind not in found:
            found.append(kind)
    return found


def _issue(script: Script, turn: Turn, kinds: list[str]) -> Issue:
    shown = clipped(turn.text, SHOWN_LIMIT)
    what = " and ".join(kinds)
    where = script.where(turn.line)
    return Issue(
        where,
        f'The line "{shown}" is {what} and tells the audience nothing new',
        f'{where} says "{shown}"; every sentence of the line is stock: {what}',
        FixKind.CREATIVE,
        _FIX,
    )
