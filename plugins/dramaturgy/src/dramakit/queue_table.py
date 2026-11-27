"""The queue as a Markdown table: a file read into items, and the items written back."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Final

from dramakit.errors import DramaError
from dramakit.queue_model import QueueItem, ReviewQueue

LOG = logging.getLogger(__name__)

HEADERS: Final = ("ID", "Plugin", "Check", "Needs", "Affects", "Status")
# A queue made before the Affects column existed has none, and is read as holding nothing back.
_OLD_HEADERS: Final = tuple(each for each in HEADERS if each != "Affects")
_UNESCAPED_PIPE: Final = re.compile(r"(?<!\\)\|")
_RULE: Final = re.compile(r"-+")
_MIN_WIDTH: Final = 3


def parse_queue(text: str, source: str) -> ReviewQueue:
    """The items of the first table in `text`; anything unclear is refused, naming `source`."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    if lines and lines[-1] == "":
        lines.pop()
    first = next((index for index, line in enumerate(lines) if _is_row(line)), None)
    if first is None:
        raise _unreadable(source, "it holds no table")
    last = first
    while last < len(lines) and _is_row(lines[last]):
        last += 1
    columns = _columns(lines[first], source, first)
    if last - first < 2 or not _is_rule(lines[first + 1], len(columns)):
        raise _unreadable(source, f"line {first + 2} should be the rule under the header")
    items = tuple(_item(lines[index], columns, source, index) for index in range(first + 2, last))
    try:
        queue = ReviewQueue(items, tuple(lines[:first]), tuple(lines[last:]), newline)
    except ValueError as error:
        raise _unreadable(source, str(error)) from error
    LOG.debug("%s holds %d items", source, len(queue.items))
    return queue


def render_queue(queue: ReviewQueue) -> str:
    """The text of a queue file; the lines around the table are kept as they were."""
    rows = [HEADERS, *(_cells(item) for item in queue.items)]
    widths = [
        max(_MIN_WIDTH, *(len(row[column]) for row in rows)) for column in range(len(HEADERS))
    ]
    table = [_line(rows[0], widths), _line(["-" * width for width in widths], widths)]
    table.extend(_line(row, widths) for row in rows[1:])
    return queue.newline.join([*queue.head, *table, *queue.tail]) + queue.newline


def _is_row(line: str) -> bool:
    return line.lstrip().startswith("|")


def _split(line: str) -> list[str] | None:
    stripped = line.strip()
    if len(stripped) < 2 or not stripped.endswith("|") or stripped.endswith("\\|"):
        return None
    return [cell.strip().replace("\\|", "|") for cell in _UNESCAPED_PIPE.split(stripped[1:-1])]


def _columns(line: str, source: str, index: int) -> tuple[str, ...]:
    cells = _split(line)
    names = tuple(cells or ())
    if tuple(name.casefold() for name in names) not in (
        tuple(each.casefold() for each in HEADERS),
        tuple(each.casefold() for each in _OLD_HEADERS),
    ):
        wanted = " | ".join(HEADERS)
        raise _unreadable(source, f"line {index + 1} should be the header | {wanted} |")
    return tuple(name.casefold() for name in names)


def _is_rule(line: str, width: int) -> bool:
    cells = _split(line)
    return (
        cells is not None and len(cells) == width and all(_RULE.fullmatch(cell) for cell in cells)
    )


def _item(line: str, columns: Sequence[str], source: str, index: int) -> QueueItem:
    cells = _split(line)
    if cells is None or len(cells) != len(columns):
        raise _unreadable(
            source, f"line {index + 1} should have {len(columns)} cells, separated by pipes"
        )
    cell = dict(zip(columns, cells, strict=True))
    try:
        return QueueItem(
            cell["id"],
            cell["plugin"],
            cell["check"],
            cell["status"],
            cell["needs"],
            _affected(cell.get("affects", "")),
        )
    except ValueError as error:
        raise _unreadable(source, f"line {index + 1}: {error}") from error


def _affected(cell: str) -> tuple[str, ...]:
    return tuple(token.strip() for token in cell.split(",") if token.strip())


def _cells(item: QueueItem) -> tuple[str, ...]:
    cells = (
        item.id,
        item.plugin,
        item.check,
        item.needs,
        ", ".join(item.affects),
        item.status,
    )
    return tuple(cell.replace("|", "\\|") for cell in cells)


def _line(cells: Sequence[str], widths: Sequence[int]) -> str:
    return (
        "| "
        + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True))
        + " |"
    )


def _unreadable(source: str, reason: str) -> DramaError:
    return DramaError(f"cannot read the queue table of {source}, so it is left as it is: {reason}")
