"""A Fountain screenplay as data: its elements, title page, hidden text and the faults found."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from dramakit.validate import require_text, require_whole

DEFAULT_SOURCE = "script.fountain"

# Letters, digits, dashes and periods: what the Fountain syntax allows between the hashes.
SCENE_NUMBER = re.compile(r"(?:[^\W_]|[.\-])+")


class Kind(StrEnum):
    """The element types of Fountain that this reader keeps."""

    SCENE_HEADING = "scene_heading"
    ACTION = "action"
    CHARACTER = "character"
    PARENTHETICAL = "parenthetical"
    DIALOGUE = "dialogue"
    LYRICS = "lyrics"
    TRANSITION = "transition"
    CENTERED = "centered"
    PAGE_BREAK = "page_break"
    SECTION = "section"
    SYNOPSIS = "synopsis"


# The other kinds are one line each.
PARAGRAPHS = frozenset({Kind.ACTION, Kind.DIALOGUE, Kind.LYRICS})
# The syntax keeps these out of the printed script: they only structure the draft.
NOT_PRINTED = frozenset({Kind.SECTION, Kind.SYNOPSIS})
# What follows a character cue inside one dialogue block.
DIALOGUE_PARTS = frozenset({Kind.DIALOGUE, Kind.PARENTHETICAL, Kind.LYRICS})


class Row(NamedTuple):
    """One line of an element's text with the line of the file it came from (0 when unknown)."""

    line: int
    text: str


@dataclass(frozen=True)
class Element:
    """One element; a character's `text` is the name alone, its `extension` the bracketed rest."""

    kind: Kind
    text: str
    # The file line that each line of `text` came from; empty for an element made by code.
    lines: tuple[int, ...] = ()
    extension: str | None = None
    dual: bool = False
    scene_number: str | None = None
    level: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.kind, Kind):
            raise ValueError(f"the kind of an element must be a Kind, got {self.kind!r}")
        self._require_text()
        self._require_fields_of_the_kind()
        lines = tuple(self.lines)
        rows = len(self.text.split("\n"))
        if lines and len(lines) != rows:
            raise ValueError(
                f"an element of kind {self.kind.value!r} with {rows} line(s) cannot come from "
                f"{len(lines)} line number(s)"
            )
        for number in lines:
            require_whole(number, "a line number of an element", 1)
        object.__setattr__(self, "lines", lines)

    @property
    def line(self) -> int:
        """The first line of the file this element came from; 0 for an element made by code."""
        return self.lines[0] if self.lines else 0

    def line_of(self, index: int) -> int:
        """The file line of the `index`-th line of the text, or 0 when the source is unknown."""
        return self.lines[index] if 0 <= index < len(self.lines) else 0

    def rows(self) -> Iterator[Row]:
        for index, text in enumerate(self.text.split("\n")):
            yield Row(self.line_of(index), text)

    def _require_text(self) -> None:
        text = self.text
        kind = self.kind.value
        if not isinstance(text, str):
            raise ValueError(
                f"the text of an element of kind {kind!r} must be a string, got {text!r}"
            )
        if self.kind is Kind.PAGE_BREAK:
            if text:
                raise ValueError(f"a page break has no text, got {text!r}")
            return
        if not text.strip():
            raise ValueError(f"an element of kind {kind!r} needs text")
        rows = text.split("\n")
        if self.kind not in PARAGRAPHS and len(rows) > 1:
            raise ValueError(f"an element of kind {kind!r} is a single line, got {text!r}")
        if self.kind in (Kind.ACTION, Kind.LYRICS) and not all(row.strip() for row in rows):
            raise ValueError(
                f"a paragraph of kind {kind!r} has no blank line; make another element"
            )
        if self.kind is Kind.DIALOGUE and not (rows[0].strip() and rows[-1].strip()):
            raise ValueError("dialogue neither begins nor ends with a blank line")

    def _require_fields_of_the_kind(self) -> None:
        if self.kind is Kind.CHARACTER:
            self._require_cue()
        elif self.extension is not None or self.dual:
            raise ValueError(
                f"only a character has an extension or a dual mark, not {self.kind.value!r}"
            )
        if self.kind is Kind.SCENE_HEADING:
            if self.scene_number is not None and not SCENE_NUMBER.fullmatch(self.scene_number):
                raise ValueError(
                    "a scene number is letters, digits, dashes and periods, "
                    f"got {self.scene_number!r}"
                )
        elif self.scene_number is not None:
            raise ValueError(f"only a scene heading has a scene number, not {self.kind.value!r}")
        if self.kind is Kind.SECTION:
            require_whole(self.level, "the level of a section", 1)
        elif self.level != 0:
            raise ValueError(f"only a section has a level, not {self.kind.value!r}")

    def _require_cue(self) -> None:
        if "(" in self.text or ")" in self.text or self.text != self.text.strip():
            raise ValueError(f"a character name has no brackets or outer spaces, got {self.text!r}")
        if self.text.endswith("^"):
            raise ValueError(
                f"a character name does not end with ^, that is the dual mark: {self.text!r}"
            )
        if self.extension is not None and not (
            "\n" not in self.extension
            and self.extension.startswith("(")
            and self.extension.endswith(")")
        ):
            raise ValueError(f"a character extension is in brackets, got {self.extension!r}")


@dataclass(frozen=True)
class TitleEntry:
    """One `Key: value` of the title page; a value on several lines is joined with newlines."""

    key: str
    value: str
    line: int = 0

    def __post_init__(self) -> None:
        require_text(self.key, "the key of a title page entry")
        if ":" in self.key or "\n" in self.key:
            raise ValueError(f"a title page key is one line without a colon, got {self.key!r}")
        if not isinstance(self.value, str):
            raise ValueError(
                f"the value of a title page entry must be a string, got {self.value!r}"
            )
        require_whole(self.line, "the line of a title page entry")


@dataclass(frozen=True)
class Hidden:
    """Text the syntax leaves out of the printed script: a note or a boneyard."""

    line: int
    text: str

    def __post_init__(self) -> None:
        require_whole(self.line, "the line of hidden text", 1)
        if not isinstance(self.text, str):
            raise ValueError(f"hidden text must be a string, got {self.text!r}")


@dataclass(frozen=True)
class Problem:
    """A fault that makes the file invalid Fountain, with where it is and what was found."""

    line: int
    message: str
    quote: str

    def __post_init__(self) -> None:
        require_whole(self.line, "the line of a problem")
        require_text(self.message, "the message of a problem")
        require_text(self.quote, "the quote of a problem")


@dataclass(frozen=True)
class Script:
    """What was read from a file: the elements in order, and everything else the file held."""

    elements: tuple[Element, ...] = ()
    title_page: tuple[TitleEntry, ...] = ()
    notes: tuple[Hidden, ...] = ()
    boneyards: tuple[Hidden, ...] = ()
    problems: tuple[Problem, ...] = ()
    # Whitespace-separated words of the whole file, markup included, as the production package
    # counts them; 0 for a script made by code.
    words: int = 0
    # The same count for the body alone, as the screenplay rates count: no title page, notes or
    # boneyards.
    body_words: int = 0
    source: str = DEFAULT_SOURCE

    def __post_init__(self) -> None:
        for name in ("elements", "title_page", "notes", "boneyards", "problems"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        require_whole(self.words, "the word count of a script")
        require_whole(self.body_words, "the word count of a script body")
        require_text(self.source, "the source of a script")

    @property
    def scenes(self) -> tuple[Element, ...]:
        return tuple(e for e in self.elements if e.kind is Kind.SCENE_HEADING)

    @property
    def speakers(self) -> tuple[str, ...]:
        """The distinct names on character cues in order of first appearance; case is ignored."""
        first: dict[str, str] = {}
        for element in self.elements:
            if element.kind is Kind.CHARACTER:
                first.setdefault(element.text.casefold(), element.text)
        return tuple(first.values())

    def where(self, line: int) -> str:
        """The place of a line in a message: `script.fountain:12`, or the file alone for line 0."""
        require_whole(line, "the line to place")
        return f"{self.source}:{line}" if line else self.source

    def rows(self, *kinds: Kind) -> Iterator[Row]:
        """The rows of every element of the given kinds, or of every element when none is given."""
        for element in self.elements:
            if not kinds or element.kind in kinds:
                yield from element.rows()

    @property
    def is_empty(self) -> bool:
        """Whether nothing would be printed: only sections, synopses and a title page, or less."""
        return all(element.kind in NOT_PRINTED for element in self.elements)
