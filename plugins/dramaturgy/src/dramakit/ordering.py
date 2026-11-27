"""The order a reader meets findings in: down a script by line, down a package by section."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence

from dramakit.findings import Finding
from dramakit.package_places import Key, Step, parse_path

# The sections of a package in document order, each with its fields in document order.
Layout = Mapping[str, Sequence[str]]

SCRIPT_SECTION = "script"

_SCRIPT_PATH = re.compile(r".*:(?P<line>[0-9]+)")
_TOKEN = re.compile(r"[0-9]+|[^0-9.\[\]]+")

# Section, item index or script line, field, and the rest of the path with its numbers as numbers.
Place = tuple[int, int, int, tuple[tuple[int, int, str], ...]]

_NO_PLACE: Place = (-1, 0, 0, ())
# The index of an item that is named by an id the package has no item for: after every position.
_UNPLACED = sys.maxsize

# The path with each id written as the position of its item; see `positional_path`.
Positional = Callable[[str], str]


def in_reading_order(
    findings: Iterable[Finding], layout: Layout | None = None, positional: Positional | None = None
) -> list[Finding]:
    """The findings by place, and by rule id within one place; equal ones keep their order.
    A path that names no section of the layout is read as a place in a script file, `file:line`.
    An item named by id (`shots[s03]`) ranks at its position, which `positional` tells; one it
    cannot place, or any when it is not given, ranks after the items named by position.
    """
    sections = layout or {}
    ranks = {section: rank for rank, section in enumerate(sections)}
    return sorted(
        findings,
        key=lambda finding: (_place(finding.path, sections, ranks, positional), finding.rule),
    )


def _place(
    path: str | None, layout: Layout, ranks: Mapping[str, int], positional: Positional | None
) -> Place:
    if path is None:
        return _NO_PLACE
    steps = parse_path(path if positional is None else positional(path))
    if steps is not None and steps[0].name in layout:
        return _package_place(steps, layout, ranks)
    return _script_place(path, ranks)


def _package_place(steps: Sequence[Step], layout: Layout, ranks: Mapping[str, int]) -> Place:
    (section, *rest) = steps
    index = _index(section.keys[0]) if section.keys else -1
    field = _rank(rest[0].name, layout[section.name]) if rest else -1
    return (ranks[section.name], index, field, _natural(section.keys[1:], rest))


def _script_place(path: str, ranks: Mapping[str, int]) -> Place:
    line = _SCRIPT_PATH.fullmatch(path)
    return (ranks.get(SCRIPT_SECTION, len(ranks)), int(line["line"]) if line else 0, 0, ())


def _index(key: Key) -> int:
    return key if isinstance(key, int) else _UNPLACED


def _rank(name: str, known: Sequence[str]) -> int:
    return known.index(name) if name in known else len(known)


def _natural(keys: Iterable[Key], steps: Iterable[Step]) -> tuple[tuple[int, int, str], ...]:
    """Tokens that sort numbers as numbers, so `risks[2]` comes before `risks[10]`; a name
    comes after the numbers and an id that was not placed after the names.
    """
    tokens = [_key_token(key) for key in keys]
    for step in steps:
        tokens.extend(_name_token(each) for each in _TOKEN.findall(step.name))
        tokens.extend(_key_token(key) for key in step.keys)
    return tuple(tokens)


def _name_token(token: str) -> tuple[int, int, str]:
    return (0, int(token), "") if token.isdigit() else (1, 0, token)


def _key_token(key: Key) -> tuple[int, int, str]:
    return (0, key, "") if isinstance(key, int) else (2, 0, key)
