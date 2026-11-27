"""What changed between two pinned input schemas of one endpoint, one row per difference."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal, get_args

from falkit.inputs_limits import LIMIT_KEYWORDS
from falkit.inputs_values import distinct, json_equal, shown, values_text
from falkit.schemas_input import InputSchema
from falkit.text import quoted

LOG = logging.getLogger(__name__)

Kind = Literal[
    "field_added",
    "field_removed",
    "required_gained",
    "required_lost",
    "type_changed",
    "values_added",
    "values_removed",
    "default_changed",
    "limit_changed",
]
KINDS: tuple[Kind, ...] = get_args(Kind)

_ARRAY = "[]"


@dataclass(frozen=True)
class SchemaChange:
    """One difference: the field path, its kind, and the value before and after it."""

    path: str
    kind: Kind
    old: object
    new: object
    # Only a limit row names which of the limit keywords it is about.
    keyword: str = ""

    def __str__(self) -> str:
        return f"{self.path}: {_DESCRIBE[self.kind](self)}"


def _as_tuple(value: object) -> tuple[object, ...]:
    return value if isinstance(value, tuple) else ()


def _names(types: object) -> str:
    return " or ".join(str(name) for name in _as_tuple(types)) or "no type"


def _shown_all(values: object, none: str) -> str:
    return ", ".join(shown(value) for value in _as_tuple(values)) or none


_DESCRIBE: dict[Kind, Callable[[SchemaChange], str]] = {
    "field_added": lambda row: f"added ({_names(row.new)})",
    "field_removed": lambda row: f"removed (it was {_names(row.old)})",
    "required_gained": lambda row: "became required",
    "required_lost": lambda row: "is no longer required",
    "type_changed": lambda row: f"type changed from {_names(row.old)} to {_names(row.new)}",
    "values_added": lambda row: f"allowed values added: {values_text(list(_as_tuple(row.new)))}",
    "values_removed": lambda row: (
        f"allowed values removed: {values_text(list(_as_tuple(row.old)))}"
    ),
    "default_changed": lambda row: (
        f"default changed from {_shown_all(row.old, 'none')} to {_shown_all(row.new, 'none')}"
    ),
    "limit_changed": lambda row: (
        f"{row.keyword} changed from {_shown_all(row.old, 'none')} to {_shown_all(row.new, 'none')}"
    ),
}


def _told_alone(path: str, changed: frozenset[str]) -> bool:
    """Whether a field that came or went is a row of its own: not list items, not inside another."""
    # Whatever lies deeper in a new field is new too, so its direct holder is the one to ask.
    holder = path.rpartition(".")[0]
    return not path.endswith(_ARRAY) and holder not in changed


def _missing_from(values: Iterable[object], others: tuple[object, ...]) -> tuple[object, ...]:
    """The values with no JSON-equal one among the others, in their own order."""
    return distinct(v for v in values if not any(json_equal(v, other) for other in others))


def _differ(before: tuple[object, ...], after: tuple[object, ...]) -> bool:
    return bool(_missing_from(before, after) or _missing_from(after, before))


def _required_change(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    was, now = old.is_required(path), new.is_required(path)
    if was == now:
        return []
    return [SchemaChange(path, "required_gained" if now else "required_lost", was, now)]


def _type_change(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    # The order of the alternatives in an `anyOf` says nothing, so the types are compared as a set.
    if set(old.types(path)) == set(new.types(path)):
        return []
    return [SchemaChange(path, "type_changed", old.types(path), new.types(path))]


def _value_changes(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    before, after = old.values(path), new.values(path)
    added, removed = _missing_from(after, before), _missing_from(before, after)
    return [
        *([SchemaChange(path, "values_added", (), added)] if added else []),
        *([SchemaChange(path, "values_removed", removed, ())] if removed else []),
    ]


def _default_change(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    before, after = distinct(old.defaults(path)), distinct(new.defaults(path))
    if not _differ(before, after):
        return []
    return [SchemaChange(path, "default_changed", before, after)]


def _limit_changes(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    found: list[SchemaChange] = []
    for keyword in LIMIT_KEYWORDS:
        before, after = distinct(old.limits(path, keyword)), distinct(new.limits(path, keyword))
        if _differ(before, after):
            found.append(SchemaChange(path, "limit_changed", before, after, keyword))
    return found


def _kept_changes(old: InputSchema, new: InputSchema, path: str) -> list[SchemaChange]:
    """The differences of a field both documents have."""
    return [
        *_required_change(old, new, path),
        *_type_change(old, new, path),
        *_value_changes(old, new, path),
        *_default_change(old, new, path),
        *_limit_changes(old, new, path),
    ]


def _arrived(schema: InputSchema, path: str) -> list[SchemaChange]:
    found = [SchemaChange(path, "field_added", (), schema.types(path))]
    if schema.is_required(path):
        found.append(SchemaChange(path, "required_gained", False, True))
    return found


def _left(schema: InputSchema, path: str) -> list[SchemaChange]:
    found = [SchemaChange(path, "field_removed", schema.types(path), ())]
    if schema.is_required(path):
        found.append(SchemaChange(path, "required_lost", True, False))
    return found


def _require_pair(old: InputSchema, new: InputSchema) -> None:
    for name, schema in (("old", old), ("new", new)):
        if not isinstance(schema, InputSchema):
            raise ValueError(f"{name} must be an InputSchema, got {quoted(schema)}")
    if old.endpoint != new.endpoint:
        raise ValueError(
            f"cannot compare the input of {quoted(old.endpoint)} "
            f"with the input of {quoted(new.endpoint)}"
        )


def schema_changes(old: InputSchema, new: InputSchema) -> tuple[SchemaChange, ...]:
    """Every difference between two input schemas of one endpoint, in the new document's order."""
    _require_pair(old, new)
    before, after = frozenset(old.paths()), frozenset(new.paths())
    appeared, vanished = after - before, before - after
    rows: list[SchemaChange] = []
    for path in dict.fromkeys([*new.paths(), *old.paths()]):
        if path in before and path in after:
            rows += _kept_changes(old, new, path)
        elif path in after and _told_alone(path, appeared):
            rows += _arrived(new, path)
        elif path in before and _told_alone(path, vanished):
            rows += _left(old, path)
    if rows:
        LOG.info(
            "the input of %s differs in %d place(s), the first: %s",
            new.endpoint,
            len(rows),
            rows[0],
        )
    else:
        LOG.debug("the input of %s is the same in both schemas", new.endpoint)
    return tuple(rows)
