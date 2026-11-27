"""Helpers for reading the text of a health report in a test."""

from __future__ import annotations

FIX = "       fix: "


def block(out: str, name: str) -> list[str]:
    """The lines of the check `name`: its own line and, when it has one, the fix under it."""
    lines = out.splitlines()
    start = next(number for number, line in enumerate(lines) if line[7:].startswith(f"{name}: "))
    return lines[start : start + 2] if lines[start + 1].startswith(FIX) else [lines[start]]
