"""How `falkit models drift` shows the differences: grouped by kind, or one JSON document."""

from __future__ import annotations

from collections.abc import Sequence

from falkit.drift_check import Drift
from falkit.schemas_diff import KINDS, Kind, SchemaChange
from falkit.text import clipped

# A new model version can change hundreds of fields; the text lists a few, the JSON all of them.
MAX_ROWS_PER_KIND = 12
EMPTY = (
    "No schema that fal sent is saved yet. The Post hook keeps the answer of every "
    "get_model_schema call, so ask for a schema first and run this again.\n"
)
REPIN = (
    "A difference is a change at fal, or a pin that has aged: "
    "scripts/pin_schemas.py --refresh pins the schema again."
)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def grouped(changes: Sequence[SchemaChange]) -> dict[Kind, list[SchemaChange]]:
    """The changes by kind, kinds in their own order and rows in the order of the document."""
    found = {kind: [row for row in changes if row.kind == kind] for kind in KINDS}
    return {kind: rows for kind, rows in found.items() if rows}


def _days(item: Drift) -> str:
    known = [
        f"{name} {day}"
        for name, day in (("saved", item.saved_on), ("pinned", item.pinned_on))
        if day
    ]
    return f" ({', '.join(known)})" if known else ""


def _kind_lines(kind: Kind, rows: Sequence[SchemaChange]) -> list[str]:
    shown = [f"      {clipped(str(row))}" for row in rows[:MAX_ROWS_PER_KIND]]
    more = len(rows) - MAX_ROWS_PER_KIND
    left = [f"      ... and {more} more, all of them are in --json"] if more > 0 else []
    return [f"    {kind} ({len(rows)})", *shown, *left]


def lines_of(item: Drift) -> list[str]:
    if not item.compared:
        return [f"--     {item.endpoint}: not compared: {clipped(item.reason)}{_days(item)}"]
    if not item.drifted:
        return [f"same   {item.endpoint}: no difference{_days(item)}"]
    head = f"DRIFT  {item.endpoint}: {_count(len(item.changes), 'difference')}{_days(item)}"
    body = [
        line for kind, rows in grouped(item.changes).items() for line in _kind_lines(kind, rows)
    ]
    return [head, *body]


def _verdict(items: Sequence[Drift]) -> str:
    compared = sum(1 for item in items if item.compared)
    drifted = sum(1 for item in items if item.drifted)
    if drifted:
        return f"Endpoints that differ: {drifted} of {compared} compared. {REPIN}"
    if compared:
        return "Every compared schema is the same as the pinned one."
    return "No saved schema could be compared with a pinned one."


def drift_text(items: Sequence[Drift]) -> str:
    if not items:
        return EMPTY
    heading = "Input schemas that fal sent, against the pinned ones:"
    rows = [line for item in items for line in lines_of(item)]
    return "\n".join([heading, *rows, "", _verdict(items)]) + "\n"


def _change_document(row: SchemaChange) -> dict[str, object]:
    return {
        "path": row.path,
        "text": str(row),
        "old": row.old,
        "new": row.new,
        "keyword": row.keyword,
    }


def _entry(item: Drift) -> dict[str, object]:
    return {
        "endpoint": item.endpoint,
        "compared": item.compared,
        "reason": item.reason,
        "saved": item.saved_on.isoformat() if item.saved_on else None,
        "pinned": item.pinned_on.isoformat() if item.pinned_on else None,
        "count": len(item.changes),
        "changes": {
            kind: [_change_document(row) for row in rows]
            for kind, rows in grouped(item.changes).items()
        },
    }


def drift_document(items: Sequence[Drift]) -> dict[str, object]:
    return {
        "differing": sum(1 for item in items if item.drifted),
        "compared": sum(1 for item in items if item.compared),
        "endpoints": [_entry(item) for item in items],
    }
