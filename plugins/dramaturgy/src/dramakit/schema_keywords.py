"""What each keyword of the supported subset decides, as a check built from the keyword's value."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeAlias

from dramakit.schema_values import is_type, number_of, same_value, value_key
from dramakit.text import SHOWN_LIMIT, clipped, counted, cut_middle

# How much of a list of values one message quotes; one value takes the shared SHOWN_LIMIT.
SHOWN_LIST = 120
# How much of the reasons an `anyOf` gives for its alternatives one message keeps.
SHOWN_REASONS = 300

_PLAIN_NAME = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class Problem:
    """One way an instance breaks a schema: where, which keyword found it, and why.
    `path` reads `shots[2].planned_s` (empty for the whole instance); a missing member sits where
    it should be. `schema_path` is the pointer to the keyword, such as `#/$defs/shot/required`.
    """

    path: str
    keyword: str
    message: str
    schema_path: str


Check: TypeAlias = Callable[[object, str], list[Problem]]


@dataclass(frozen=True)
class Schema:
    """A subschema as a list of checks; an instance fits it when none of them finds a problem."""

    checks: tuple[Check, ...] = ()

    def problems(self, instance: object, path: str) -> list[Problem]:
        return [problem for check in self.checks for problem in check(instance, path)]


def member_path(parent: str, name: str) -> str:
    """`shots[2].id` for the member `id`; a name with odd characters is quoted in brackets."""
    if not _PLAIN_NAME.fullmatch(name):
        return f"{parent}[{json.dumps(name, ensure_ascii=False)}]"
    return f"{parent}.{name}" if parent else name


def item_path(parent: str, index: int) -> str:
    return f"{parent}[{index}]"


def shown(value: object) -> str:
    """A value as a message names it: text quoted and cut short, a container by its size."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, Mapping):
        return f"an object of {counted(len(value), 'member')}"
    if isinstance(value, list):
        return f"an array of {counted(len(value), 'item')}"
    # The repr of a text spells out a newline or a no-break space, which a reader must see.
    return cut_middle(repr(value), SHOWN_LIMIT)


def never(where: str) -> Check:
    """The schema `false`."""

    def check(instance: object, path: str) -> list[Problem]:
        return [Problem(path, "false", "nothing is allowed here", where)]

    return check


def has_type(names: Sequence[str], where: str) -> Check:
    wanted = " or ".join(names)

    def check(instance: object, path: str) -> list[Problem]:
        if any(is_type(instance, name) for name in names):
            return []
        return [Problem(path, "type", f"{shown(instance)} is not of type {wanted}", where)]

    return check


def is_one_of(options: Sequence[object], where: str) -> Check:
    listed = clipped(", ".join(shown(option) for option in options), SHOWN_LIST)

    def check(instance: object, path: str) -> list[Problem]:
        if any(same_value(instance, option) for option in options):
            return []
        return [Problem(path, "enum", f"{shown(instance)} is not one of {listed}", where)]

    return check


def is_equal_to(expected: object, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if same_value(instance, expected):
            return []
        message = f"{shown(instance)} is not the one value allowed, {shown(expected)}"
        return [Problem(path, "const", message, where)]

    return check


def has_members(names: Sequence[str], where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, Mapping):
            return []
        return [
            Problem(member_path(path, name), "required", "member is required but missing", where)
            for name in names
            if name not in instance
        ]

    return check


def fits_members(members: Mapping[str, Schema]) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, Mapping):
            return []
        return [
            problem
            for name, schema in members.items()
            if name in instance
            for problem in schema.problems(instance[name], member_path(path, name))
        ]

    return check


def has_no_other_members(known: Collection[str], where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, Mapping):
            return []
        return [
            Problem(
                member_path(path, name),
                "additionalProperties",
                "member is not one the contract defines",
                where,
            )
            for name in instance
            if name not in known
        ]

    return check


def fits_other_members(known: Collection[str], schema: Schema) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, Mapping):
            return []
        return [
            problem
            for name in instance
            if name not in known
            for problem in schema.problems(instance[name], member_path(path, name))
        ]

    return check


def fits_items(schema: Schema) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, list):
            return []
        return [
            problem
            for index, item in enumerate(instance)
            for problem in schema.problems(item, item_path(path, index))
        ]

    return check


def has_at_least_items(limit: int, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, list) or len(instance) >= limit:
            return []
        message = f"has {counted(len(instance), 'item')}, fewer than the {limit} it needs"
        return [Problem(path, "minItems", message, where)]

    return check


def has_at_least_members(limit: int, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, dict) or len(instance) >= limit:
            return []
        message = f"has {counted(len(instance), 'member')}, fewer than the {limit} it needs"
        return [Problem(path, "minProperties", message, where)]

    return check


def has_unique_items(where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, list):
            return []
        first: dict[Hashable, int] = {}
        problems: list[Problem] = []
        for index, item in enumerate(instance):
            earlier = first.setdefault(value_key(item), index)
            if earlier != index:
                message = f"item repeats the one at {item_path(path, earlier)}"
                problems.append(Problem(item_path(path, index), "uniqueItems", message, where))
        return problems

    return check


def is_long_enough(limit: int, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, str) or len(instance) >= limit:
            return []
        message = f"{shown(instance)} is shorter than {counted(limit, 'character')}"
        return [Problem(path, "minLength", message, where)]

    return check


def is_short_enough(limit: int, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, str) or len(instance) <= limit:
            return []
        message = f"{shown(instance)} is longer than {counted(limit, 'character')}"
        return [Problem(path, "maxLength", message, where)]

    return check


def matches(source: str, compiled: re.Pattern[str], where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, str) or compiled.search(instance) is not None:
            return []
        message = f"{shown(instance)} does not match the pattern {source!r}"
        return [Problem(path, "pattern", message, where)]

    return check


def is_at_least(limit: float, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        number = number_of(instance)
        if number is None or number >= limit:
            return []
        return [Problem(path, "minimum", f"{shown(instance)} is below the minimum {limit}", where)]

    return check


def is_at_most(limit: float, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        number = number_of(instance)
        if number is None or number <= limit:
            return []
        return [Problem(path, "maximum", f"{shown(instance)} is above the maximum {limit}", where)]

    return check


def is_above(limit: float, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        number = number_of(instance)
        if number is None or number > limit:
            return []
        message = f"{shown(instance)} is not above {limit}"
        return [Problem(path, "exclusiveMinimum", message, where)]

    return check


def fits_all(schemas: Sequence[Schema]) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        return [problem for schema in schemas for problem in schema.problems(instance, path)]

    return check


def fits_any(schemas: Sequence[Schema], where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        tried = [schema.problems(instance, path) for schema in schemas]
        if any(not found for found in tried):
            return []
        reasons = "; ".join(
            f"({number}) {_first_reason(found, path)}" for number, found in enumerate(tried, 1)
        )
        message = f"fits none of the {len(schemas)} alternatives: {reasons}"
        return [Problem(path, "anyOf", clipped(message, SHOWN_REASONS), where)]

    return check


def fits_none(schema: Schema, described: str, where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if schema.problems(instance, path):
            return []
        return [Problem(path, "not", f"fits a schema it must not fit: {described}", where)]

    return check


def fits_conditionally(test: Schema, then: Schema | None, other: Schema | None) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        chosen = then if not test.problems(instance, path) else other
        return [] if chosen is None else chosen.problems(instance, path)

    return check


def needs_together(requirements: Mapping[str, Sequence[str]], where: str) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        if not isinstance(instance, Mapping):
            return []
        return [
            Problem(
                member_path(path, name),
                "dependentRequired",
                f"member is required when {trigger!r} is present",
                where,
            )
            for trigger, names in requirements.items()
            if trigger in instance
            for name in names
            if name not in instance
        ]

    return check


def refers_to(name: str, definitions: Mapping[str, Schema]) -> Check:
    def check(instance: object, path: str) -> list[Problem]:
        return definitions[name].problems(instance, path)

    return check


def _first_reason(found: Sequence[Problem], base: str) -> str:
    """The first problem of an alternative, placed relative to the instance it was tried on."""
    first = found[0]
    place = first.path[len(base) :].lstrip(".")
    more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
    return (f"{place}: " if place else "") + first.message + more
