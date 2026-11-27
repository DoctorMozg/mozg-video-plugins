"""The Markdown the views are made of: a marked document, sections and tables of data."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from dramakit.export_text import tidy_number
from dramakit.text import one_line
from dramakit.view_part import ViewPart

T = TypeVar("T")

_SEPARATOR = "--"


def cell_text(value: object) -> str:
    """A value as it is shown in a table cell: on one line, a list joined, nothing for None.
    A pipe is escaped, as it would end the cell.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(tidy_number(value))
    if isinstance(value, list | tuple):
        return ", ".join(cell_text(item) for item in value)
    return one_line(str(value)).replace("|", "\\|")


@dataclass(frozen=True)
class Column(Generic[T]):
    """A column of a table: its heading and what it shows of an item. An optional column is
    left out when it shows nothing for any item, so a field that no record holds takes no room.
    """

    heading: str
    shows: Callable[[T], object]
    optional: bool = False


def table(columns: Sequence[Column[T]], items: Sequence[T]) -> list[str]:
    """The lines of a table with one row for each item."""
    if not columns:
        raise ValueError("a table needs at least one column")
    cells = [[cell_text(column.shows(item)) for column in columns] for item in items]
    kept = [
        place
        for place, column in enumerate(columns)
        if not column.optional or any(row[place] for row in cells)
    ]
    lines = [_row(columns[place].heading for place in kept), _row(_SEPARATOR for _ in kept)]
    lines.extend(_row(row[place] for place in kept) for row in cells)
    return lines


def records(columns: Sequence[Column[T]], items: Sequence[T]) -> list[str]:
    """The table of the items, or `None.` where the package holds none."""
    return table(columns, items) if items else ["None."]


def section(heading: str, body: Sequence[str]) -> list[str]:
    return [f"## {heading}", "", *body]


def document(part: ViewPart, title: str, blocks: Iterable[Sequence[str]]) -> str:
    """The mark of the part, the title and the blocks, each set off by a blank line."""
    lines = [part.mark, f"# {one_line(title)}"]
    for block in blocks:
        lines.extend(["", *block])
    return "\n".join(lines) + "\n"


def _row(cells: Iterable[str]) -> str:
    return "| " + " | ".join(cells) + " |"
