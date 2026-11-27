"""A pinned input schema as a table: each field with its type, need, default, purpose and values."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.config import STALE_AFTER_DAYS
from falkit.inputs_limits import LIMITS, limit_text
from falkit.inputs_values import distinct, shown, values_text
from falkit.models import ModelKind
from falkit.schemas_input import InputSchema
from falkit.text import clipped, one_line, quoted

# The allowed values come last and are not padded: a long list makes only its own row long.
HEADINGS = ("field", "type", "required", "default", "description", "allowed")
# What a cell holds when the schema has nothing to say there.
EMPTY = "-"
IN_A_VARIANT = "in a variant"
# The padded columns are as wide as their widest cell, so a long cell is cut to keep the rest close.
DEFAULT_WIDTH = 24
SUMMARY_WIDTH = 100
# The longest shipped list is 28 values, which a run of whole numbers cuts to four entries.
TABLE_VALUES = 40

_ARRAY = "[]"
_GAP = "  "
# A full stop only ends a sentence before a space, so "v2.5" and "1.5x" stay in one piece.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s")


@dataclass(frozen=True)
class FieldRow:
    """One line of the table: a field path and what the schema says about it, as text."""

    path: str
    types: str
    required: str
    default: str
    summary: str
    allowed: str

    def cells(self) -> tuple[str, ...]:
        return (self.path, self.types, self.required, self.default, self.summary, self.allowed)


def first_sentence(text: str) -> str:
    """The text up to its first full stop, question or exclamation mark that ends a word."""
    return _SENTENCE_END.split(one_line(text), maxsplit=1)[0]


def _requirement(schema: InputSchema, path: str) -> str:
    if path.endswith(_ARRAY):
        return EMPTY
    if schema.is_always_required(path):
        return "yes"
    return IN_A_VARIANT if schema.is_required(path) else "no"


def _default(schema: InputSchema, path: str) -> str:
    defaults = schema.defaults(path)
    return clipped(shown(defaults[0]), DEFAULT_WIDTH) if defaults else EMPTY


def _allowed(schema: InputSchema, path: str) -> str:
    values = distinct(schema.values(path))
    limits = [
        limit_text(limit, bound)
        for limit in LIMITS
        for bound in dict.fromkeys(schema.limits(path, limit.keyword))
    ]
    parts = [values_text(values, TABLE_VALUES), *limits] if values else limits
    return "; ".join(parts) or EMPTY


def _row(schema: InputSchema, path: str) -> FieldRow:
    return FieldRow(
        path=path,
        types=" or ".join(schema.types(path)) or "any",
        required=_requirement(schema, path),
        default=_default(schema, path),
        summary=clipped(first_sentence(schema.description(path)), SUMMARY_WIDTH) or EMPTY,
        allowed=_allowed(schema, path),
    )


def _in_form_order(schema: InputSchema) -> list[str]:
    """The paths with the top-level fields in fal's own order, each followed by what lies in it."""
    by_field: dict[str, list[str]] = {name: [] for name in schema.ordered_properties}
    for path in schema.paths():
        by_field[path.partition(".")[0].removesuffix(_ARRAY)].append(path)
    return [path for paths in by_field.values() for path in paths]


def field_rows(schema: InputSchema) -> tuple[FieldRow, ...]:
    """A row for every field path of the schema, nested ones and the items of arrays included."""
    if not isinstance(schema, InputSchema):
        raise ValueError(f"schema must be an InputSchema, got {quoted(schema)}")
    return tuple(_row(schema, path) for path in _in_form_order(schema))


def _line(cells: Sequence[str], widths: Sequence[int]) -> str:
    # The last column is not padded, and the line has no trailing blanks.
    padded = [cell.ljust(width) for cell, width in zip(cells, widths, strict=False)]
    return _GAP.join([*padded, cells[-1]]).rstrip()


def table_text(rows: Sequence[FieldRow]) -> str:
    """The rows under a header line, columns aligned; every cell is data, so it is folded first."""
    lines = [HEADINGS, *(tuple(one_line(cell) for cell in row.cells()) for row in rows)]
    widths = [max(len(line[column]) for line in lines) for column in range(len(HEADINGS) - 1)]
    return "\n".join(_line(line, widths) for line in lines) + "\n"


def legend(rows: Sequence[FieldRow]) -> str:
    """What the `required` column means below the top level; empty when nothing needs saying."""
    notes = []
    if any("." in row.path for row in rows):
        notes.append("a nested field is required only once its parent is sent")
    if any(row.required == IN_A_VARIANT for row in rows):
        notes.append(f"{IN_A_VARIANT!r} means only some forms of the parent object need it")
    return f"note: {'; '.join(notes)}\n" if notes else ""


def schema_heading(schema: InputSchema, kind: ModelKind) -> str:
    """The endpoint, its kind of request and how old the pinned schema is, on one line."""
    days = schema.age_days
    old = f"{days} day old" if days == 1 else f"{days} days old"
    return f"{schema.endpoint}  ({kind}; schema pinned {schema.fetched_on}, {old})"


def schema_table(schema: InputSchema, kind: ModelKind) -> str:
    """What `falkit schema ENDPOINT` prints: the heading, the table and a note if it needs one."""
    rows = field_rows(schema)
    blocks = [f"{schema_heading(schema, kind)}\n", table_text(rows), legend(rows)]
    return "\n".join(block for block in blocks if block)


def stale_notice(schema: InputSchema) -> str:
    """A warning for stderr when the pinned schema is old enough that fields may have changed."""
    if not schema.is_stale:
        return ""
    return (
        f"falkit: warning: the schema of {schema.endpoint} was pinned on "
        f"{schema.fetched_on}, {schema.age_days} days ago, over {STALE_AFTER_DAYS}; fields may "
        "have changed since, so pin it again with scripts/pin_schemas.py --refresh\n"
    )
