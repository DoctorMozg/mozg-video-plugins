"""What the advisory checks on action lines share: the rows to search and the way to word a find."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Kind, Row, Script
from dramakit.validate import require_text

# Straight, curly and angle quotation marks, which is what English text is written with.
LEFT_QUOTES = '"\N{LEFT DOUBLE QUOTATION MARK}\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}'
RIGHT_QUOTES = '"\N{RIGHT DOUBLE QUOTATION MARK}\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}'

# Fountain marks emphasis with *, ** and _, and the marks are not words.
_EMPHASIS = re.compile(r"[*_]")
_QUOTED = re.compile(f"[{LEFT_QUOTES}][^{LEFT_QUOTES}{RIGHT_QUOTES}]*[{RIGHT_QUOTES}]")
# A row names this many terms at most, so that one dense line cannot fill a message.
_LISTED_TERMS = 4


def action_paragraphs(script: Script) -> Iterator[tuple[Row, ...]]:
    """The rows of each action paragraph: no emphasis marks, single spaces, no empty rows."""
    for element in script.elements:
        if element.kind is Kind.ACTION:
            rows = (Row(row.line, _spaced(_EMPHASIS.sub("", row.text))) for row in element.rows())
            if paragraph := tuple(row for row in rows if row.text):
                yield paragraph


def narration(script: Script) -> Iterator[Row]:
    """The action rows with what is said or shown in quotation marks left out."""
    for paragraph in action_paragraphs(script):
        for row in paragraph:
            if text := unquoted(row.text):
                yield Row(row.line, text)


def unquoted(text: str) -> str:
    """The text on one line, with whatever stands in quotation marks left out."""
    return _spaced(_QUOTED.sub(" ", text))


def _spaced(text: str) -> str:
    return " ".join(text.split())


def caseless(*alternatives: str) -> str:
    """A group of regular expressions that match in any case."""
    return f"(?i:{'|'.join(alternatives)})"


def found_terms(pattern: re.Pattern[str], text: str) -> list[str]:
    """What the pattern matches in the text, once each, as written but on one line."""
    seen: dict[str, str] = {}
    for match in pattern.finditer(text):
        shown = _spaced(match[0])
        seen.setdefault(shown.casefold(), shown)
    return list(seen.values())


def listed(terms: Sequence[str]) -> str:
    """The terms in quotes, joined by commas; past the limit the rest is counted."""
    shown = ", ".join(f'"{term}"' for term in terms[:_LISTED_TERMS])
    more = len(terms) - _LISTED_TERMS
    return shown if more <= 0 else f"{shown} and {more} more"


@dataclass(frozen=True)
class Lexicon:
    """Words that an action line should not hold, and how a find of them is worded."""

    pattern: re.Pattern[str]
    what: str
    condition: str
    fix: str

    def __post_init__(self) -> None:
        if not isinstance(self.pattern, re.Pattern):
            raise ValueError(f"the pattern of a lexicon must be compiled, got {self.pattern!r}")
        for name in ("what", "condition", "fix"):
            require_text(getattr(self, name), f"the {name} of a lexicon")

    def issues(self, script: Script) -> list[Issue]:
        """One issue for each row of narration that holds a word of the lexicon."""
        found: list[Issue] = []
        for row in narration(script):
            terms = found_terms(self.pattern, row.text)
            if terms:
                found.append(
                    Issue(
                        script.where(row.line),
                        f"{self.what}: {listed(terms)}",
                        f"{script.source}: {self.condition}",
                        FixKind.CREATIVE,
                        self.fix,
                    )
                )
        return found
