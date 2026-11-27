"""The items of a queue as lines of text, for the command that prints them."""

from __future__ import annotations

from collections.abc import Sequence

from dramakit.queue_model import QueueItem
from dramakit.text import counted, one_line
from dramakit.view import INDENT


def item_lines(item: QueueItem) -> list[str]:
    lines = [f"{item.id}  {one_line(item.plugin)}  {one_line(item.status)}"]
    lines.append(f"{INDENT}{one_line(item.check)}")
    if item.needs:
        lines.append(f"{INDENT}needs: {one_line(item.needs)}")
    if item.affects:
        lines.append(f"{INDENT}affects: {', '.join(item.affects)}")
    return lines


def listing_text(items: Sequence[QueueItem]) -> str:
    lines = [line for item in items for line in item_lines(item)]
    lines.append(counted(len(items), "item"))
    return "\n".join(lines) + "\n"
