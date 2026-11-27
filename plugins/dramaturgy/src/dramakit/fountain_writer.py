"""Writes a Script as Fountain text in one fixed layout that reads back as the same script.
A forcing mark (. ! @ >) is written only where plain text would read back as another element.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace

from dramakit.fountain import DIALOGUE_PARTS, Element, Kind, Script, TitleEntry
from dramakit.fountain_clean import TWO_SPACES
from dramakit.fountain_parser import parse
from dramakit.text import counted, shown

LOG = logging.getLogger(__name__)

Unit = Sequence[Element]
Forms = Callable[[Element], list[str]]
_INDENT = " " * 4
# How much of an element is quoted when it cannot be written.
_QUOTE_LIMIT = 40


def write(script: Script) -> str:
    """The text of `script`: its title page, then one block per unit, a blank line apart.
    Notes and boneyards are not part of a script and are left out.
    """
    if not isinstance(script, Script):
        raise ValueError(f"the script to write must be a Script, got {type(script).__name__}")
    blocks = [_title_page(script.title_page)] if script.title_page else []
    blocks.extend(_block(unit) for unit in _units(script.elements))
    if script.notes or script.boneyards:
        LOG.info(
            "left out %s and %s, which a written script does not carry",
            counted(len(script.notes), "note"),
            counted(len(script.boneyards), "boneyard"),
        )
    return "\n\n".join(blocks) + "\n" if blocks else ""


def _units(elements: Iterable[Element]) -> Iterator[Unit]:
    """Groups a character cue with the speech after it; every other element stands alone."""
    unit: list[Element] = []
    for element in elements:
        in_speech = bool(unit) and unit[0].kind is Kind.CHARACTER
        if in_speech and element.kind in DIALOGUE_PARTS:
            unit.append(element)
            continue
        if element.kind in (Kind.DIALOGUE, Kind.PARENTHETICAL):
            raise ValueError(f"{_describe(element)} has no character cue before it")
        if unit:
            yield unit
        unit = [element]
    if unit:
        yield unit


def _block(unit: Unit) -> str:
    """The first form of the unit that is read back as the same elements."""
    wanted = _content(unit)
    for form in _forms(unit):
        if _content(parse(form).elements) == wanted:
            return form
    raise ValueError(f"{_describe(unit[0])} cannot be written without changing its meaning")


def _content(elements: Iterable[Element]) -> tuple[Element, ...]:
    """The elements without line numbers, which written text cannot keep."""
    return tuple(replace(element, lines=()) for element in elements)


def _describe(element: Element) -> str:
    where = f" on line {element.line}" if element.line else ""
    kind = element.kind.value.replace("_", " ")
    return f"the {kind} {shown(element.text, _QUOTE_LIMIT)}{where}"


def _forms(unit: Unit) -> list[str]:
    """The ways to write the unit, the plainest first."""
    head = unit[0]
    return _speech_forms(unit) if head.kind is Kind.CHARACTER else _FORMS[head.kind](head)


def _heading_forms(element: Element) -> list[str]:
    number = f" #{element.scene_number}#" if element.scene_number else ""
    return [f"{element.text}{number}", f".{element.text}{number}"]


def _action_forms(element: Element) -> list[str]:
    return [element.text, f"!{element.text}"]


def _transition_forms(element: Element) -> list[str]:
    return [element.text, f"> {element.text}"]


def _centered_forms(element: Element) -> list[str]:
    return [f"> {element.text} <"]


def _page_break_forms(element: Element) -> list[str]:
    return ["==="]


def _section_forms(element: Element) -> list[str]:
    return [f"{'#' * element.level} {element.text}"]


def _synopsis_forms(element: Element) -> list[str]:
    return [f"= {element.text}"]


def _lyrics_forms(element: Element) -> list[str]:
    return [_sung(element)]


def _sung(element: Element) -> str:
    return "\n".join(f"~{row}" for row in element.text.split("\n"))


def _speech_forms(unit: Unit) -> list[str]:
    cue, *parts = unit
    marks = (f" {cue.extension}" if cue.extension else "") + (" ^" if cue.dual else "")
    speech = _speech(parts)
    return [f"{cue.text}{marks}\n{speech}", f"@{cue.text}{marks}\n{speech}"]


def _speech(parts: Sequence[Element]) -> str:
    lines: list[str] = []
    previous: Element | None = None
    for part in parts:
        # Two songs in a row would read back as one, so a line of two spaces ends the first.
        if previous is not None and previous.kind is part.kind is Kind.LYRICS:
            lines.append(TWO_SPACES)
        lines.append(_speech_part(part))
        previous = part
    return "\n".join(lines)


def _speech_part(part: Element) -> str:
    if part.kind is Kind.PARENTHETICAL:
        return f"({part.text})"
    if part.kind is Kind.LYRICS:
        return _sung(part)
    return "\n".join(row or TWO_SPACES for row in part.text.split("\n"))


_FORMS: dict[Kind, Forms] = {
    Kind.SCENE_HEADING: _heading_forms,
    Kind.ACTION: _action_forms,
    Kind.TRANSITION: _transition_forms,
    Kind.CENTERED: _centered_forms,
    Kind.PAGE_BREAK: _page_break_forms,
    Kind.SECTION: _section_forms,
    Kind.SYNOPSIS: _synopsis_forms,
    Kind.LYRICS: _lyrics_forms,
}


def _title_page(entries: Sequence[TitleEntry]) -> str:
    text = "\n".join(_entry(entry) for entry in entries)
    read = parse(text).title_page
    if [(e.key, e.value) for e in read] != [(e.key, e.value) for e in entries]:
        raise ValueError(
            "the title page cannot be written without changing its meaning: it must open with "
            "a key such as Title, and every key and value line must be plain text"
        )
    return text


def _entry(entry: TitleEntry) -> str:
    if "\n" not in entry.value:
        return f"{entry.key}: {entry.value}".rstrip()
    lines = "\n".join(f"{_INDENT}{line}" for line in entry.value.split("\n"))
    return f"{entry.key}:\n{lines}"
