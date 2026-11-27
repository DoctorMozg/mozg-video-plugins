"""CHR-026: the style line names no generic place, era or object, and asks for no edit."""

from __future__ import annotations

import logging

from dramakit.family_terms import StyleKind, StyleWords
from dramakit.findings import FixKind, Issue, Severity
from dramakit.ledger_anchors import BRIEF_SHOWN_LIMIT
from dramakit.list_words import and_list
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)

PATH = "brief.style_line"
_KEEP = "Keep the style line to medium, light, palette and texture"


def style_words(subject: Subject) -> list[Issue]:
    """CHR-026: the plan adds the style line to every plate and shot prompt. A video model draws a
    setting it names into shots where it does not belong; an edit it asks for fights every take.
    """
    line = subject.brief.style_line
    if line is None or is_blank(line):
        raise Unavailable("the brief has no style line")
    words = subject.catalog.families.style
    if words is None:
        raise Unavailable("the family table lists no style words")
    issues = [
        issue
        for issue in (_setting_issue(line, words), _edit_issue(line, words))
        if issue is not None
    ]
    LOG.debug("the style line holds %d kinds of style word a prompt should not carry", len(issues))
    return issues


def _setting_issue(line: str, words: StyleWords) -> Issue | None:
    said = words.said(StyleKind.SETTING, line)
    if not said:
        return None
    them, they = ("it", "it does") if len(said) == 1 else ("them", "they do")
    return Issue(
        PATH,
        f"The style line names {_listed(said)}, and the plan adds the line to every plate and shot "
        f"prompt, so a video model can draw {them} into shots where {they} not belong.",
        f"{PATH} is {shown(line, BRIEF_SHOWN_LIMIT)} and it holds {_listed(said)}",
        FixKind.CREATIVE,
        f"{_KEEP}, and stage a place, an era or an object in the shots that show it.",
    )


def _edit_issue(line: str, words: StyleWords) -> Issue | None:
    said = words.said(StyleKind.EDIT, line)
    if not said:
        return None
    return Issue(
        PATH,
        f"The style line asks for an edit with {_listed(said)}, while every take prompt asks for "
        "one continuous shot, so the two contradict each other in every take.",
        f"{PATH} is {shown(line, BRIEF_SHOWN_LIMIT)} and it asks for {_listed(said)}",
        FixKind.CREATIVE,
        f"{_KEEP}, and leave the cuts to the shot list and the edit.",
        # The link from edit words to cuts inside a take is not measured, so they only warn.
        at_most=Severity.WARNING,
    )


def _listed(said: tuple[str, ...]) -> str:
    return and_list([shown(phrase) for phrase in said])
