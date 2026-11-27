"""A row of the journal as a value, and how it is written to a line and read back."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from falkit.journal_fields import JournalRowError, check_fields
from falkit.ledger_events import MAX_LINE_BYTES
from falkit.strict_json import loads_strict
from falkit.text import quoted
from falkit.validate import is_number

# Bumped when a field changes its meaning; a row of another version is damaged to this reader.
SCHEMA_VERSION: Final = 1
# The head fields in the order they are written; the rest of a row belongs to its kind.
HEAD_NAMES: Final = ("call", "request_id", "film", "plan_id", "step_id", "endpoint")
_RESERVED: Final = frozenset((*HEAD_NAMES, "v", "kind", "t"))


def _required(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise JournalRowError(f"{name} must be a non-empty text, got {quoted(value)}")
    return value


def _optional(value: object, name: str) -> str | None:
    if value is not None and (not isinstance(value, str) or not value):
        raise JournalRowError(f"{name} must be a text or absent, got {quoted(value)}")
    return value


@dataclass(frozen=True)
class Head:
    """Which call a row is about and, when known, where it came from: the key rows join by."""

    call: str
    endpoint: str
    request_id: str | None = None
    film: str | None = None
    plan_id: str | None = None
    step_id: str | None = None

    def __post_init__(self) -> None:
        _required(self.call, "call")
        _required(self.endpoint, "endpoint")
        for name in ("request_id", "film", "plan_id", "step_id"):
            _optional(getattr(self, name), name)

    @classmethod
    def from_document(cls, document: Mapping[str, object]) -> Head:
        return cls(
            call=_required(document.get("call"), "call"),
            endpoint=_required(document.get("endpoint"), "endpoint"),
            request_id=_optional(document.get("request_id"), "request_id"),
            film=_optional(document.get("film"), "film"),
            plan_id=_optional(document.get("plan_id"), "plan_id"),
            step_id=_optional(document.get("step_id"), "step_id"),
        )

    def as_fields(self) -> dict[str, str]:
        found = {name: getattr(self, name) for name in HEAD_NAMES}
        return {name: value for name, value in found.items() if value is not None}


@dataclass(frozen=True)
class Row:
    """One line of the journal: its kind, its time, its head, and the fields of its kind."""

    kind: str
    t: float
    head: Head
    fields: Mapping[str, object]

    def __post_init__(self) -> None:
        if not is_number(self.t) or self.t < 0:
            raise JournalRowError(f"t must be a number of seconds, got {quoted(self.t)}")
        check_fields(self.kind, self.fields)
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))

    def text(self, name: str) -> str | None:
        value = self.fields.get(name)
        return value if isinstance(value, str) else None

    def mapping(self, name: str) -> Mapping[str, object] | None:
        value = self.fields.get(name)
        return value if isinstance(value, dict) else None


def encode_row(row: Row) -> bytes:
    """One line of ASCII JSON with its newline; a row too long to read back is refused."""
    body: dict[str, object] = {"v": SCHEMA_VERSION, "kind": row.kind, "t": round(row.t, 3)}
    body.update(row.head.as_fields())
    body.update(sorted(row.fields.items()))
    try:
        line = json.dumps(body, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise JournalRowError(f"the {row.kind} row cannot be written as JSON: {error}") from error
    data = line.encode("ascii") + b"\n"
    if len(data) > MAX_LINE_BYTES:
        raise JournalRowError(
            f"the {row.kind} row is {len(data)} bytes, over the limit of {MAX_LINE_BYTES}"
        )
    return data


def decode_row(raw: bytes) -> Row:
    """Reads one line; anything that is not a whole, valid row raises JournalRowError."""
    try:
        document = loads_strict(raw.decode("utf-8"))
    except ValueError as error:
        raise JournalRowError(f"the line is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise JournalRowError(f"the line must be a JSON object, got {quoted(document)}")
    if document.get("v") != SCHEMA_VERSION:
        raise JournalRowError(f"v must be {SCHEMA_VERSION}, got {quoted(document.get('v'))}")
    t = document.get("t")
    if not is_number(t):
        raise JournalRowError(f"t must be a number, got {quoted(t)}")
    own = {name: value for name, value in document.items() if name not in _RESERVED}
    return Row(str(document.get("kind")), float(t), Head.from_document(document), own)
