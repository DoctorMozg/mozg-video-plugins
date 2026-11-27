"""Reads Fountain text into a Script: its elements, title page, hidden text and the faults found.
A missing blank line after a heading is forgiven; one before it joins the heading to the action.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import groupby

from dramakit import fountain_syntax as syntax
from dramakit.fountain import DEFAULT_SOURCE, DIALOGUE_PARTS, Element, Kind, Problem, Script
from dramakit.fountain_clean import BYTE_ORDER_MARK, TWO_SPACES, Line, clean, ends_block
from dramakit.fountain_title import split_title_page
from dramakit.text import counted

# A line number of the file and the text on that line.
Row = tuple[int, str]
SingleLine = Callable[[Line], Element | None]


def parse(text: str, source: str = DEFAULT_SOURCE) -> Script:
    """Reads `text` as a Fountain script; `source` is the name that findings give the file."""
    cleaned = clean(text)
    title_page, body = split_title_page(cleaned.lines)
    elements, problems = _BodyReader().read(body)
    words = len(text.removeprefix(BYTE_ORDER_MARK).split())
    script = Script(
        elements=tuple(elements),
        title_page=title_page,
        notes=cleaned.notes,
        boneyards=cleaned.boneyards,
        problems=_ordered((*cleaned.problems, *problems)),
        words=words,
        body_words=sum(len(line.text.split()) for line in body),
        source=source,
    )
    if script.is_empty:
        script = replace(script, problems=_ordered((*script.problems, _empty(words))))
    return script


class _BodyReader:
    """Walks the blocks of the script body and collects the elements and problems in them."""

    def __init__(self) -> None:
        self._elements: list[Element] = []
        self._problems: list[Problem] = []

    def read(self, lines: Sequence[Line]) -> tuple[list[Element], list[Problem]]:
        # An element starts at the top of a block or right after a one-line element, which is why
        # action under a heading is its own element and a heading under action is part of it.
        for block in _blocks(lines):
            position = 0
            while position < len(block):
                position = self._read_unit(block, position)
        return self._elements, self._problems

    def _read_unit(self, block: Sequence[Line], position: int) -> int:
        """Reads the element that starts at `position` and returns where the next one starts."""
        line = block[position]
        if not line.text.strip():
            return position + 1
        if (single := _single_line(line)) is not None:
            self._elements.append(single)
            return position + 1
        for read in (self._lyrics, self._cue):
            end = read(block, position)
            if end is not None:
                return end
        return self._action(block, position)

    def _lyrics(self, block: Sequence[Line], position: int) -> int | None:
        """Reads a run of lines that start with a tilde; None if the unit is not one."""
        rows: list[Row] = []
        end = position
        while end < len(block) and (sung := syntax.lyric(block[end].text)) is not None:
            if sung:
                rows.append((block[end].number, sung))
            end += 1
        if end == position:
            return None
        if rows:
            self._elements.append(_paragraph(Kind.LYRICS, rows))
        return end

    def _cue(self, block: Sequence[Line], position: int) -> int | None:
        """Reads a character cue with the rest of the block as its speech; None without speech."""
        line = block[position]
        found = syntax.cue(line.text)
        if found is None:
            return None
        parts = _dialogue(block[position + 1 :])
        if not parts:
            return None
        if found.dual and not self._follows_dialogue():
            self._problems.append(self._lonely_dual(line))
        self._elements.append(
            Element(
                Kind.CHARACTER,
                found.name,
                (line.number,),
                extension=found.extension,
                dual=found.dual,
            )
        )
        self._elements.extend(parts)
        return len(block)

    def _action(self, block: Sequence[Line], position: int) -> int:
        """Reads lines up to the next line of spaces as one paragraph of action."""
        rows: list[Row] = []
        end = position
        while end < len(block) and block[end].text.strip():
            text = block[end].text
            if end == position and (forced := syntax.forced_action(text)) is not None:
                text = forced
            if row := syntax.action_text(text):
                rows.append((block[end].number, row))
            end += 1
        if rows:
            self._elements.append(_paragraph(Kind.ACTION, rows))
        return end

    def _follows_dialogue(self) -> bool:
        return bool(self._elements) and self._elements[-1].kind in DIALOGUE_PARTS

    def _lonely_dual(self, line: Line) -> Problem:
        previous = f"of kind {self._elements[-1].kind.value!r}" if self._elements else "missing"
        return Problem(
            line.number,
            "A dual-dialogue mark (^) has no first speaker before it.",
            f"line {line.number} is a character cue ending in ^, and the element before it "
            f"is {previous}",
        )


class _Dialogue:
    """Sorts the lines after a character cue into dialogue, delivery notes and lyrics."""

    def __init__(self) -> None:
        self.parts: list[Element] = []
        self._kind: Kind | None = None
        self._rows: list[Row] = []

    def add(self, line: Line) -> None:
        if line.text == TWO_SPACES:
            self._two_spaces(line.number)
        elif (delivery := syntax.parenthetical(line.text)) is not None:
            self.close()
            self.parts.append(Element(Kind.PARENTHETICAL, delivery, (line.number,)))
        elif (sung := syntax.lyric(line.text)) is None:
            self._row(Kind.DIALOGUE, line.number, line.text.strip())
        elif sung:
            self._row(Kind.LYRICS, line.number, sung)

    def close(self) -> None:
        """Keeps the run of rows in progress as an element, minus the empty rows at its end."""
        if self._kind is not None:
            while not self._rows[-1][1]:
                self._rows.pop()
            self.parts.append(_paragraph(self._kind, self._rows))
        self._kind, self._rows = None, []

    def _two_spaces(self, number: int) -> None:
        # Inside speech the line is an empty row of it; anywhere else it only ends the run.
        if self._kind is Kind.DIALOGUE:
            self._rows.append((number, ""))
        else:
            self.close()

    def _row(self, kind: Kind, number: int, text: str) -> None:
        if kind is not self._kind:
            self.close()
            self._kind = kind
        self._rows.append((number, text))


def _dialogue(lines: Iterable[Line]) -> list[Element]:
    dialogue = _Dialogue()
    for line in lines:
        dialogue.add(line)
    dialogue.close()
    return dialogue.parts


def _blocks(lines: Iterable[Line]) -> Iterator[list[Line]]:
    for blank, group in groupby(lines, key=lambda line: ends_block(line.text)):
        if not blank:
            yield list(group)


def _paragraph(kind: Kind, rows: Sequence[Row]) -> Element:
    return Element(kind, "\n".join(text for _, text in rows), tuple(number for number, _ in rows))


def _single_line(line: Line) -> Element | None:
    for read in _SINGLE_LINE:
        element = read(line)
        if element is not None:
            return element
    return None


def _section(line: Line) -> Element | None:
    found = syntax.section(line.text)
    if found is None:
        return None
    level, text = found
    return Element(Kind.SECTION, text, (line.number,), level=level)


def _synopsis(line: Line) -> Element | None:
    text = syntax.synopsis(line.text)
    return Element(Kind.SYNOPSIS, text, (line.number,)) if text is not None else None


def _page_break(line: Line) -> Element | None:
    return Element(Kind.PAGE_BREAK, "", (line.number,)) if syntax.is_page_break(line.text) else None


def _heading(line: Line) -> Element | None:
    found = syntax.heading(line.text)
    if found is None:
        return None
    return Element(Kind.SCENE_HEADING, found.text, (line.number,), scene_number=found.number)


def _centered(line: Line) -> Element | None:
    text = syntax.centered(line.text)
    return Element(Kind.CENTERED, text, (line.number,)) if text is not None else None


def _transition(line: Line) -> Element | None:
    text = syntax.transition(line.text)
    return Element(Kind.TRANSITION, text, (line.number,)) if text is not None else None


# The loosest test comes last: INT.TO: is a heading before it is a transition.
_SINGLE_LINE: tuple[SingleLine, ...] = (
    _section,
    _synopsis,
    _page_break,
    _heading,
    _centered,
    _transition,
)


def _empty(words: int) -> Problem:
    return Problem(
        0,
        "The script is empty: it has no scene heading, action or dialogue.",
        f"the file has {counted(words, 'word')}, and none of them is in an element that is printed",
    )


def _ordered(problems: Iterable[Problem]) -> tuple[Problem, ...]:
    return tuple(sorted(problems, key=lambda problem: problem.line))
