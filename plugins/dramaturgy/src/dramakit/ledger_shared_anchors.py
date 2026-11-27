"""CHR-027: no two characters name the same item in their identity anchors."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from itertools import combinations
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import BRIEF_SHOWN_LIMIT, anchors_of
from dramakit.ledger_text import words_of
from dramakit.list_words import and_list
from dramakit.package import Character
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# Sex and age are shared by most casts and tell no figure from another in a frame.
_SEEN = ("hair", "outfit", "base_expression", "build")
# An item ends a clause on its noun, so a clause ends at a mark and before the words that join two.
_MARKS = re.compile(r"[,;]")
_JOINS = frozenset({"and", "with"})
_LEADING = frozenset({"a", "an", "the", "or", "in", "on", "of", "at", "over", "under", "into"})
# A modifier and its noun at least: one shared word is mostly a colour.
_MIN_WORDS = 2


class _Field(NamedTuple):
    """An anchor of a character, with where it is written and the word lists of its clauses."""

    path: str
    value: str
    clauses: tuple[tuple[str, ...], ...]


def shared_anchors(subject: Subject) -> list[Issue]:
    """CHR-027: two characters whose anchors end a clause on the same words carry the same item,
    so every prompt that shows both says it twice and a model can give it to either.
    """
    cast: dict[str, tuple[_Field, ...]] = {}
    for position, character in enumerate(subject.package.characters):
        fields = _fields(position, character)
        if fields and character.id not in cast:
            cast[character.id] = fields
    if len(cast) < 2:
        raise Unavailable("fewer than two characters carry identity anchors to compare")
    issues = [
        issue
        for (first, of_first), (second, of_second) in combinations(cast.items(), 2)
        for one in of_first
        for other in of_second
        if (issue := _shared(first, one, second, other)) is not None
    ]
    LOG.debug("%d anchors of %d characters share an item", len(issues), len(cast))
    return issues


def _fields(position: int, character: Character) -> tuple[_Field, ...]:
    return tuple(
        _Field(
            f"characters[{position}].identity_anchors.{anchor.field}",
            anchor.value,
            _clauses(anchor.value),
        )
        for anchor in anchors_of(character)
        if anchor.field in _SEEN
    )


def _clauses(value: str) -> tuple[tuple[str, ...], ...]:
    clauses: list[tuple[str, ...]] = []
    for part in _MARKS.split(value):
        clause: list[str] = []
        for word in [*words_of(part), "and"]:
            if word in _JOINS:
                if clause:
                    clauses.append(tuple(clause))
                clause = []
            else:
                clause.append(word)
    return tuple(clauses)


def _item(one: Sequence[str], other: Sequence[str]) -> tuple[str, ...]:
    """The words two clauses end on, without the words that only lead into a phrase."""
    size = 0
    while size < min(len(one), len(other)) and one[-1 - size] == other[-1 - size]:
        size += 1
    shared = list(one[len(one) - size :])
    while shared and shared[0] in _LEADING:
        shared.pop(0)
    return tuple(shared)


def _shared(first: str, one: _Field, second: str, other: _Field) -> Issue | None:
    items = list(
        dict.fromkeys(
            item
            for mine in one.clauses
            for theirs in other.clauses
            if len(item := _item(mine, theirs)) >= _MIN_WORDS
        )
    )
    if not items:
        return None
    said = and_list([shown(" ".join(item)) for item in items])
    return Issue(
        other.path,
        f"Characters {shown(first)} and {shown(second)} both carry {said} in their identity "
        "anchors, so a prompt that shows the two says it twice and a model can give it to either.",
        f"{one.path} is {shown(one.value, BRIEF_SHOWN_LIMIT)} and {other.path} is "
        f"{shown(other.value, BRIEF_SHOWN_LIMIT)}",
        FixKind.CREATIVE,
        "Change the item on one of the two, so that each anchor names what only that character "
        "has: the anchors go into every prompt word for word (CHR-009), so the bible is where the "
        "two are told apart.",
    )
