"""The title page of a Fountain script: the `Key: value` lines that open the file."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import takewhile

from dramakit.fountain import TitleEntry
from dramakit.fountain_clean import Line, ends_block

# Only these keys open a title page, so action that happens to contain a colon is left alone.
_OPENING_KEY = re.compile(
    r"(?:title|credit|authors?|source|notes|draft date|date|contact(?: info)?|copyright)\s*:",
    re.IGNORECASE,
)
_KEY = re.compile(r"[^\W\d_][\w .'-]*")
# A value goes on over lines that are indented by three spaces or a tab.
_CONTINUATION = re.compile(r"(?: {3}|\t)")


@dataclass
class _Entry:
    key: str
    line: int
    parts: list[str]

    def freeze(self) -> TitleEntry:
        return TitleEntry(self.key, "\n".join(part for part in self.parts if part), self.line)


def split_title_page(lines: Sequence[Line]) -> tuple[tuple[TitleEntry, ...], tuple[Line, ...]]:
    """The title page entries, if the file opens with one, and the lines that follow it.
    A first block with anything but key lines and continuations is no title page: all lines return.
    """
    start = next((i for i, line in enumerate(lines) if not ends_block(line.text)), None)
    if start is None:
        return (), tuple(lines)
    block = list(takewhile(lambda line: not ends_block(line.text), lines[start:]))
    if not _OPENING_KEY.match(block[0].text):
        return (), tuple(lines)
    entries = _read_entries(block)
    if entries is None:
        return (), tuple(lines)
    return tuple(entry.freeze() for entry in entries), tuple(lines[start + len(block) :])


def _read_entries(block: Sequence[Line]) -> list[_Entry] | None:
    """The entries of a block that opens with a key line, or None if any line fits no entry."""
    entries: list[_Entry] = []
    for line in block:
        if _CONTINUATION.match(line.text):
            entries[-1].parts.append(line.text.strip())
            continue
        key, colon, value = line.text.partition(":")
        if not colon or not _KEY.fullmatch(key):
            return None
        entries.append(_Entry(key.rstrip(), line.number, [value.strip()]))
    return entries
