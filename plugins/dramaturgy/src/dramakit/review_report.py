"""The lines a review command prints, which carry text of a model and of a package."""

from __future__ import annotations

from collections.abc import Iterable

from dramakit.text import clipped

# A line is cut to this many characters, so a long quote cannot flood the terminal.
LINE_LIMIT = 400


def report_text(lines: Iterable[str]) -> str:
    """The lines on one safe line each, as `one_line` makes them, ended by a line break."""
    return "".join(f"{clipped(line, LINE_LIMIT)}\n" for line in lines)
