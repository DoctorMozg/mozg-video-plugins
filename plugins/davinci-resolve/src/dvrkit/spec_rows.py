"""Rows of a spec: one stated fact each, read strictly, ordered, and checked for repeats."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal, cast, get_args

from dvrkit.spec_fields import SPEC_OF, FieldSpec, FieldValue, parse_value
from dvrkit.spec_reading import (
    bool_of,
    choice_of,
    date_of,
    fail,
    line_of,
    list_of,
    object_of,
    shown,
    url_of,
    words_of,
)

Evidence = Literal["page", "report"]
Confidence = Literal["h", "m", "l"]

EVIDENCES: tuple[str, ...] = get_args(Evidence)
# Ordered from the weakest, so the weakest of several rows comes first.
CONFIDENCES: tuple[str, ...] = ("l", "m", "h")
MAX_QUOTE = 400
MAX_NOTE = 240
_ROW_KEYS = frozenset(
    (
        "field",
        "value",
        "unit",
        "evidence",
        "source_id",
        "source_url",
        "quote",
        "confidence",
        "fetched_on",
    )
)
_SOURCE_ID = re.compile(r"S[0-9]{1,3}[a-z]?")
_ORDER = {name: position for position, name in enumerate(SPEC_OF)}


@dataclass(frozen=True)
class Row:
    """One stated fact: the value as written, its normalised form and where it came from.
    A `warn_only` row cannot fail a file that the other rows of its field accept."""

    scope: str
    field: str
    stated: str
    value: FieldValue
    unit: str | None
    evidence: Evidence
    source_id: str
    source_url: str
    quote: str
    confidence: Confidence
    fetched_on: date
    note: str | None
    warn_only: bool = False

    @property
    def id(self) -> str:
        return f"{self.scope}.{self.field}[{self.source_id}]"


@dataclass(frozen=True)
class Source:
    """A page the rows cite; `fetched_on` is the oldest date among its rows."""

    source_id: str
    url: str
    fetched_on: date
    evidence: Evidence
    rows: int


def _g(number: object) -> str:
    return f"{number:.10g}" if isinstance(number, int | float) else str(number)


def _stated(raw: object, spec: FieldSpec, unit: str | None) -> str:
    """The value the way a person writes it, unit included."""
    suffix = f" {unit}" if unit else ""
    if isinstance(raw, bool):
        return "yes" if raw else "no"
    if isinstance(raw, list):
        return ", ".join(_g(item) for item in raw) + suffix
    if isinstance(raw, dict):
        return _stated_object(raw, spec, suffix)
    return f"{_g(raw)}{suffix}"


def _stated_object(raw: dict[str, object], spec: FieldSpec, suffix: str) -> str:
    if spec.kind == "size":
        return f"{raw['width']}x{raw['height']}{suffix}"
    if spec.kind == "ratio_range":
        low, high = raw.get("min"), raw.get("max")
        if low is not None and high is not None:
            return f"{low} to {high}"
        return f"from {low}" if low is not None else f"up to {high}"
    if set(raw) == {"min", "max"}:
        return f"{_g(raw['min'])} to {_g(raw['max'])}{suffix}"
    signs = (("min", ">="), ("above", ">"), ("max", "<="), ("below", "<"))
    return " and ".join(f"{sign}{_g(raw[key])}" for key, sign in signs if key in raw) + suffix


def _unit_of(raw: object, spec: FieldSpec, where: str) -> tuple[str | None, float]:
    if not spec.units:
        if raw is not None:
            fail(where, f"unit must be null for this field, got {shown(raw)}")
        return None, 1.0
    unit = choice_of(raw, tuple(spec.units), "unit", where)
    return unit, spec.units[unit]


def _warn_only(entry: Mapping[str, object], where: str) -> bool:
    if "warn_only" not in entry:
        return False
    flag = bool_of(entry["warn_only"], f"{where}.warn_only")
    if flag and "note" not in entry:
        fail(where, "a warn-only row needs a note that says why")
    return flag


def _read_row(
    raw: object, scope: str, index: int, catalog: Mapping[str, FieldSpec], verified_on: date
) -> Row:
    where = f"{scope}[{index}]"
    entry = object_of(raw, _ROW_KEYS, where, optional=frozenset({"note", "warn_only"}))
    field = entry["field"]
    if not isinstance(field, str) or field not in catalog:
        fail(where, f"field {shown(field)} is not in the catalog of {scope}")
    source_id = entry["source_id"]
    if not isinstance(source_id, str) or not _SOURCE_ID.fullmatch(source_id):
        fail(where, f"source_id {shown(source_id)} is not a source id such as S3 or S16a")
    where = f"{scope}.{field}[{source_id}]"
    spec = catalog[field]
    unit, factor = _unit_of(entry["unit"], spec, where)
    value = parse_value(entry["value"], spec, factor, where)
    fetched_on = date_of(entry["fetched_on"], "fetched_on", where)
    if fetched_on > verified_on:
        fail(where, f"fetched_on {fetched_on} is after verified_on {verified_on}")
    return Row(
        scope=scope,
        field=field,
        stated=_stated(entry["value"], spec, unit),
        value=value,
        unit=unit,
        evidence=cast(Evidence, choice_of(entry["evidence"], EVIDENCES, "evidence", where)),
        source_id=source_id,
        source_url=url_of(entry["source_url"], where),
        quote=line_of(entry["quote"], "quote", where, MAX_QUOTE),
        confidence=cast(
            Confidence, choice_of(entry["confidence"], CONFIDENCES, "confidence", where)
        ),
        fetched_on=fetched_on,
        note=words_of(entry["note"], "note", where, MAX_NOTE) if "note" in entry else None,
        warn_only=_warn_only(entry, where),
    )


def refuse_repeats(rows: Iterable[Row]) -> None:
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if (row.field, row.source_id) in seen:
            fail(row.id, "the row appears twice")
        seen.add((row.field, row.source_id))


def read_rows(
    raw: object, scope: str, catalog: Mapping[str, FieldSpec], verified_on: date
) -> tuple[Row, ...]:
    items = list_of(raw, "rows", scope)
    if not items:
        fail(scope, "needs at least one row")
    rows = tuple(_read_row(item, scope, i, catalog, verified_on) for i, item in enumerate(items))
    refuse_repeats(rows)
    return rows


def source_order(source_id: str) -> tuple[int, str]:
    """S3 before S10, S16a before S16b."""
    digits = re.match(r"S([0-9]+)", source_id)
    return (int(digits.group(1)) if digits else 0), source_id


def in_catalog_order(rows: Iterable[Row]) -> tuple[Row, ...]:
    return tuple(sorted(rows, key=lambda row: (_ORDER[row.field], source_order(row.source_id))))
