"""The lines and the JSON that `data` prints: a listing of entries, and one entry in full."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from dramakit.data_entry import Entry
from dramakit.data_text import value_text
from dramakit.text import counted, one_line
from dramakit.view import INDENT, evidence_json, evidence_lines


def listing_text(entries: Sequence[Entry]) -> str:
    lines: list[str] = []
    for entry in entries:
        lines.append(f"{entry.id}  {entry.summary}" if entry.summary else entry.id)
        lines.append(f"{INDENT}{one_line(entry.what)}")
    lines.append(counted(len(entries), "entry", "entries"))
    return "\n".join(lines) + "\n"


def listing_json(kind: str, entries: Sequence[Entry]) -> dict[str, object]:
    # The sources are most of the data; `show` gives them for the one entry that needs them.
    return {
        "kind": kind,
        "entries": [
            {"id": entry.id, "what": entry.what, "values": dict(entry.values)} for entry in entries
        ],
    }


def entry_text(entry: Entry, today: date) -> str:
    lines = [entry.id, f"{INDENT}{one_line(entry.what)}"]
    lines.extend(f"{label}: {value_text(value)}" for label, value in entry.values.items())
    if entry.rows:
        lines.append(f"rows: {len(entry.rows)}")
        lines.extend(f"{INDENT}{row}" for row in entry.rows)
    else:
        lines.append(f"evidence: {len(entry.evidence)}")
        lines.extend(evidence_lines(entry.evidence, today))
    return "\n".join(lines) + "\n"


def entry_json(kind: str, entry: Entry, today: date) -> dict[str, object]:
    data: dict[str, object] = {
        "kind": kind,
        "id": entry.id,
        "what": entry.what,
        "values": dict(entry.values),
    }
    if entry.rows:
        data["rows"] = list(entry.rows)
    else:
        data["evidence"] = evidence_json(entry.evidence, today)
    return data
