"""Structural checks of a Fountain script: it reads as Fountain, and it carries no metadata."""

from __future__ import annotations

import re
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Element, Hidden, Kind, Script
from dramakit.text import SHOWN_LIMIT, clipped, shown

_DASHES = "-" + chr(0x2013) + chr(0x2014)
_DASH = rf"\s*(?:[{_DASHES}]|to)\s*"
_CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?"
_NUMBER = r"\d+(?:[.,]\d+)?"
_UNIT = r"(?:s|secs?|seconds?|mins?|minutes?|ms|f|frames?)\.?"
# A clock time or a length of time, alone and perhaps hedged: `0:08`, `0:00-0:04`, `about 8 s`.
_TIMING = re.compile(
    rf"(?:~|@|at |about |approx\.? |approximately |around |roughly )?\s*"
    rf"(?:{_CLOCK}(?:{_DASH}{_CLOCK})?|{_NUMBER}(?:{_DASH}{_NUMBER})?\s*{_UNIT})",
    re.IGNORECASE,
)
# A name that starts with a letter and holds a digit, like the ids of a package: `b1`, `A001_C003`.
_ID = re.compile(r"(?=[^\d]*\d)[A-Za-z][A-Za-z0-9_.-]*")
_LABELLED_NUMBER = re.compile(
    r"(?:act|scene|sc|shot|sh|beat|take|clip|cue|sequence|seq|episode|ep|panel|frame|segment"
    r"|line)[ #.:]*\d+[a-z]?",
    re.IGNORECASE,
)
_BRACKETED = re.compile(r"\[(?P<square>[^\[\]]*)\]|\{(?P<curly>[^{}]*)\}|\((?P<round>[^()]*)\)")

_DELIMITERS = {"note": ("[[", "]]"), "boneyard": ("/*", "*/")}
_APART = {"id": "ids", "timing": "durations"}

# A fault with the line it is on, so that faults of different kinds can be put in file order.
Located = tuple[int, Issue]


def parses(script: Script) -> list[Issue]:
    """One issue for each fault the reader found; the message and quote are the reader's own."""
    return [
        Issue(script.where(problem.line), problem.message, problem.quote)
        for problem in script.problems
    ]


def no_metadata(script: Script) -> list[Issue]:
    """Notes, boneyards, scene numbers, bracketed ids and timings, in file order.
    Only a bracket that holds nothing else counts, so `(8 seconds of silence)` is left alone.
    """
    found = [
        *(_hidden(script, note, "note") for note in script.notes),
        *(_hidden(script, yard, "boneyard") for yard in script.boneyards),
        *_scene_numbers(script),
        *_brackets(script),
    ]
    return [issue for _, issue in sorted(found, key=lambda located: located[0])]


def _hidden(script: Script, hidden: Hidden, what: str) -> Located:
    opening, closing = _DELIMITERS[what]
    issue = Issue(
        script.where(hidden.line),
        f"A {what} stays in the script: {opening}{clipped(hidden.text, SHOWN_LIMIT)}{closing}",
        f"{script.source}: the script text has no {what}",
        FixKind.CREATIVE,
        "Move what it says into the sidecar script map or into the action, then delete it.",
    )
    return hidden.line, issue


def _scene_numbers(script: Script) -> Iterator[Located]:
    for heading in script.scenes:
        if heading.scene_number is not None:
            issue = Issue(
                script.where(heading.line),
                f"The scene heading {shown(heading.text)} carries the scene "
                f"number #{heading.scene_number}#",
                f"{script.source}: a scene heading has no scene number",
                FixKind.MECHANICAL,
                "Delete the scene number; the sidecar script map names the scenes.",
            )
            yield heading.line, issue


def _brackets(script: Script) -> Iterator[Located]:
    for element in script.elements:
        for row in element.rows():
            for match in _BRACKETED.finditer(_as_written(element, row.text)):
                if what := _metadata_in(match):
                    yield row.line, _bracket_issue(script, row.line, match[0], what)


def _as_written(element: Element, text: str) -> str:
    # The text of a parenthetical is what is inside its brackets, so they go back before the search.
    return f"({text})" if element.kind is Kind.PARENTHETICAL else text


def _metadata_in(match: re.Match[str]) -> str | None:
    """`timing` or `id` when the whole bracket is one; round brackets are never an id."""
    inner = next(part for part in match.groups() if part is not None).strip()
    if _TIMING.fullmatch(inner):
        return "timing"
    # Round brackets are common in prose and in direction, so ids are looked for in the others.
    is_round = match["round"] is not None
    if not is_round and (_ID.fullmatch(inner) or _LABELLED_NUMBER.fullmatch(inner)):
        return "id"
    return None


def _bracket_issue(script: Script, line: int, bracket: str, what: str) -> Issue:
    return Issue(
        script.where(line),
        f"A bracketed {what} stays in the script: {clipped(bracket, SHOWN_LIMIT)}",
        f"{script.source}: the script text has no bracketed {what}",
        FixKind.MECHANICAL,
        f"Delete it; the sidecar script map keeps {_APART[what]} apart from the text.",
    )
