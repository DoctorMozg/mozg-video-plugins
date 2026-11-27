"""Takes notes and boneyards out of a script text, keeping the line numbers of what is left."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass

from dramakit.fountain import Hidden, Problem
from dramakit.text import SHOWN_LIMIT, clipped, is_blank

BYTE_ORDER_MARK = chr(0xFEFF)
# Unlike any other line of whitespace it is not blank: it is an empty row inside dialogue.
TWO_SPACES = "  "
# What closes each kind of hidden text and how far it may run before it counts as unclosed.
_CLOSING = {
    "boneyard": ("*/", "to the end of the file"),
    "note": ("]]", "before the next blank line"),
}

_BONEYARD = re.compile(r"/\*(?P<body>.*?)(?:(?P<close>\*/)|\Z)", re.DOTALL)
# A blank line ends a note, but a line of exactly two spaces does not, as in dialogue.
_BREAK = rf"\n(?!{TWO_SPACES}\n)\s*\n"
_NOTE = re.compile(rf"\[\[(?P<body>.*?)(?:(?P<close>\]\])|(?={_BREAK})|\Z)", re.DOTALL)


@dataclass(frozen=True)
class Line:
    """A line of text with the number it had in the file."""

    number: int
    text: str


@dataclass(frozen=True)
class Cleaned:
    """The lines that remain, numbered as in the file, and what was taken out."""

    lines: tuple[Line, ...]
    notes: tuple[Hidden, ...]
    boneyards: tuple[Hidden, ...]
    problems: tuple[Problem, ...]


def clean(text: str) -> Cleaned:
    """Cuts every `[[note]]` and `/* boneyard */` from `text` and reports the unclosed ones."""
    if not isinstance(text, str):
        raise ValueError(f"the script text must be a string, got {type(text).__name__}")
    text = text.removeprefix(BYTE_ORDER_MARK).replace("\r\n", "\n").replace("\r", "\n")
    starts = [0] + [index + 1 for index, char in enumerate(text) if char == "\n"]
    origin = list(range(len(text)))
    problems: list[Problem] = []

    # An unclosed boneyard runs to the end of the file; an unclosed note stops at a blank line,
    # stays in the text and is only reported.
    boneyards, spans = [], []
    for match in _BONEYARD.finditer(text):
        line = bisect_right(starts, match.start())
        boneyards.append(Hidden(line, match["body"].strip()))
        spans.append(match.span())
        if not match["close"]:
            problems.append(_unclosed(line, "boneyard", match[0]))
    work, origin = _cut(text, origin, spans)

    notes, spans = [], []
    for match in _NOTE.finditer(work):
        line = bisect_right(starts, origin[match.start()])
        if match["close"]:
            notes.append(Hidden(line, match["body"].strip()))
            spans.append(match.span())
        else:
            problems.append(_unclosed(line, "note", match[0]))
    work, origin = _cut(work, origin, spans)

    ordered = sorted(problems, key=lambda problem: problem.line)
    return Cleaned(
        tuple(_numbered(work, origin, starts)), tuple(notes), tuple(boneyards), tuple(ordered)
    )


def ends_block(text: str) -> bool:
    """Whether a line ends a block: only whitespace, but exactly two spaces are dialogue."""
    if not isinstance(text, str):
        raise ValueError(f"a line must be a string, got {type(text).__name__}")
    return is_blank(text) and text != TWO_SPACES


def _unclosed(line: int, what: str, opening: str) -> Problem:
    closer, ending = _CLOSING[what]
    return Problem(
        line,
        f"A {what} is opened and not closed {ending}.",
        f'line {line} begins "{clipped(opening, SHOWN_LIMIT)}" and no closing {closer} follows '
        f"{ending}",
    )


def _cut(text: str, origin: list[int], spans: list[tuple[int, int]]) -> tuple[str, list[int]]:
    """`text` without the spans. A line that the cut empties goes with its line break."""
    gone = bytearray(len(text))
    for start, end in spans:
        gone[start:end] = b"\x01" * (end - start)
    kept: list[int] = []
    row: list[int] = []
    touched = False
    for index, char in enumerate(text):
        if gone[index]:
            touched = True
        elif char != "\n":
            row.append(index)
        else:
            if not _emptied(text, row, touched):
                kept.extend(row)
                kept.append(index)
            row, touched = [], False
    if not _emptied(text, row, touched):
        kept.extend(row)
    return "".join(text[i] for i in kept), [origin[i] for i in kept]


def _emptied(text: str, row: list[int], touched: bool) -> bool:
    return touched and all(text[i].isspace() for i in row)


def _numbered(text: str, origin: list[int], starts: list[int]) -> list[Line]:
    lines: list[Line] = []
    position = 0
    for row in text.split("\n"):
        if position < len(text):
            lines.append(Line(bisect_right(starts, origin[position]), row))
        position += len(row) + 1
    return lines
