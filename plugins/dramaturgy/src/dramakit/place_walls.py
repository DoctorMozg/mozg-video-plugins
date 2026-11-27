"""The doors, windows and stairs of a place spec and the wall each is set in."""

from __future__ import annotations

import re
from typing import NamedTuple

# The word lists are the plugin's own; a wall named in other words is not read, so the check
# misses rather than invents. UNTESTED against a corpus of specs.
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n")
_CLAUSES = re.compile(r"[,;]")
_PARTS = re.compile(r"\s+and\s+", re.IGNORECASE)
_ELEMENT = re.compile(r"\b(?:doors?|doorways?|windows?|stair(?:s|case|cases|way|ways)?)\b", re.I)
_SIDE = (
    r"(?:left|right|back|far|near|front|rear|side|north|south|east|west|end|opposite|long|short"
    r"|entrance|camera)"
)
_WALL = re.compile(
    rf"\b(?:{_SIDE}(?:-hand)?(?: and |[ ]))+walls?\b"
    r"|\bwalls? (?:behind|opposite|facing|beside|next to) (?:the |a |an )?\w+",
    re.IGNORECASE,
)
_RULE = "Each door, window and stair is set in a wall and none stands free in the room"


class FixedElement(NamedTuple):
    """A door, window or stair as the spec words it, and the wall it names, if any."""

    word: str
    wall: str | None


def fixed_elements(spec: str) -> list[FixedElement]:
    """Each element of the spec once, with the wall of its part, its clause or the next part of
    its clause (`a door and a window in the left wall` sets both in it); a wall named in another
    clause or sentence is not borrowed.
    """
    found: dict[str, str | None] = {}
    for sentence in _SENTENCES.split(spec):
        for clause in _CLAUSES.split(sentence):
            for word, wall in _of_clause(clause):
                if found.get(word) is None:
                    found[word] = wall
    return [FixedElement(word, wall) for word, wall in found.items()]


def _of_clause(clause: str) -> list[tuple[str, str | None]]:
    parts = _PARTS.split(clause)
    found: list[tuple[str, str | None]] = []
    for place, part in enumerate(parts):
        words = [each.group(0).lower() for each in _ELEMENT.finditer(part)]
        if not words:
            continue
        wall = next(
            (m.group(0).lower() for each in parts[place:] if (m := _WALL.search(each))), None
        )
        found.extend((word, wall) for word in words)
    return found


def walls_sentence(spec: str) -> str | None:
    """The sentence a place plate says about its fixed elements: each is set in a wall, with the
    walls the spec names; None when the spec holds no door, window or stair.
    """
    elements = fixed_elements(spec)
    if not elements:
        return None
    by_wall: dict[str, list[str]] = {}
    for element in elements:
        if element.wall is not None:
            by_wall.setdefault(element.wall, []).append(element.word)
    if not by_wall:
        return f"{_RULE}."
    placed = ", ".join(f"the {_and(words)} in the {wall}" for wall, words in by_wall.items())
    return f"{_RULE}: {placed}."


def _and(words: list[str]) -> str:
    return " and the ".join(words)
