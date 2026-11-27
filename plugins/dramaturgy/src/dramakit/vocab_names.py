"""CHR-008: no character carries a name that language models choose again and again."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.names import NameList, NameSet
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, shown, words


class _Hit(NamedTuple):
    kind: str
    name: str


class _Match(NamedTuple):
    row: str
    hits: list[_Hit]


def _words(text: str) -> list[str]:
    # An apostrophe or a hyphen stays inside a word, so "Mara's father" is not named Mara.
    return words(folded(text), hyphenated=True)


def _holds_run(parts: list[str], run: list[str]) -> bool:
    return any(parts[at : at + len(run)] == run for at in range(len(parts) - len(run) + 1))


def _ends_with(parts: list[str], run: list[str]) -> bool:
    return parts[-len(run) :] == run


def _hits(parts: list[str], listed: NameList) -> list[_Hit]:
    # A given name may stand anywhere in the name, a family name only at its end.
    kinds: tuple[tuple[str, tuple[str, ...], Callable[[list[str], list[str]], bool]], ...] = (
        ("given", listed.given, _holds_run),
        ("family", listed.family, _ends_with),
        ("full", listed.full, _holds_run),
    )
    return [
        _Hit(kind, name)
        for kind, names, found_in in kinds
        for name in names
        if (run := _words(name)) and found_in(parts, run)
    ]


def _matches(name: str, names: NameSet) -> list[_Match]:
    parts = _words(name)
    found = [(listed, _hits(parts, listed)) for listed in names.lists]
    return [_Match(f"names:{names.id}/{listed.id}", hits) for listed, hits in found if hits]


def _distinct(matches: list[_Match]) -> list[_Hit]:
    """The names found, once each, though several lists may hold the same one."""
    first: dict[tuple[str, str], _Hit] = {}
    for match in matches:
        for hit in match.hits:
            first.setdefault((hit.kind, folded(hit.name)), hit)
    return list(first.values())


def _issue(position: int, character_id: str, name: str, matches: list[_Match]) -> Issue:
    place = f"characters[{position}].name"
    chosen = ", ".join(f"the {hit.kind} name {shown(hit.name)}" for hit in _distinct(matches))
    rows = "; ".join(
        f"{match.row} lists {', '.join(f'{hit.kind} {shown(hit.name)}' for hit in match.hits)}"
        for match in matches
    )
    return Issue(
        place,
        f"Character {shown(character_id)} is named {shown(name)}, and models choose "
        f"{chosen} again and again.",
        f"{place} is {shown(name)}, and {rows}",
        FixKind.CREATIVE,
        "Give the character a name that fits the world of the story and is on none of these lists.",
    )


def default_names(subject: Subject) -> list[Issue]:
    if not subject.package.characters:
        raise Unavailable("the package declares no character")
    names = subject.catalog.names
    found = [
        (position, character, _matches(character.name, names))
        for position, character in enumerate(subject.package.characters)
    ]
    return [
        _issue(position, character.id, character.name, matches)
        for position, character, matches in found
        if matches
    ]
