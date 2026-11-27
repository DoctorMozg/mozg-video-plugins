"""Evidence and bindings as lines of text, shared by the commands that show a rule or a rate."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from dramakit.evidence import Binds, Evidence
from dramakit.text import one_line

INDENT = "    "


def binds_text(binds: Binds) -> str:
    return " ".join(f"{key}={value}" for key, value in binds.as_dict().items())


def evidence_lines(entries: Sequence[Evidence], today: date) -> list[str]:
    """The entries numbered from one, one after the other; the caller writes the heading."""
    return [
        line
        for number, entry in enumerate(entries, start=1)
        for line in _entry_lines(number, entry, today)
    ]


def evidence_json(entries: Sequence[Evidence], today: date) -> list[dict[str, object]]:
    return [{**entry.as_dict(), "freshness": entry.freshness(today).value} for entry in entries]


def _entry_lines(number: int, entry: Evidence, today: date) -> list[str]:
    checked = "not checked" if entry.verified_on is None else f"checked {entry.verified_on}"
    lines = [
        f"{number}. {entry.kind.value}, {checked} ({entry.freshness(today).value})",
        f"{INDENT}source: {one_line(entry.source)}",
        f"{INDENT}population: {one_line(entry.population)}",
    ]
    if entry.n is not None:
        lines.append(f"{INDENT}n: {entry.n}")
    if entry.note is not None:
        lines.append(f"{INDENT}note: {one_line(entry.note)}")
    return lines
