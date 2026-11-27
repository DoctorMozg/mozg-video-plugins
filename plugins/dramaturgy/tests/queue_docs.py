"""Small makers and readers the queue tests share: items, queues, and the command on a file."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from dramakit.app import main
from dramakit.queue_model import OPEN, QueueItem, ReviewQueue

Json = dict[str, Any]

ENCODING = "utf-8"


def item(item_id: str = "Q1", **changes: object) -> QueueItem:
    """An open item of a dramaturgy check, with the fields the test changes."""
    fields: dict[str, Any] = {
        "id": item_id,
        "plugin": "dramaturgy",
        "check": "Run experiment E2.",
        "status": OPEN,
    }
    return QueueItem(**{**fields, **changes})


def queue_of(*items: QueueItem, **changes: object) -> ReviewQueue:
    return ReviewQueue(items, **changes)  # type: ignore[arg-type]


def run_queue(*argv: str) -> tuple[int, str, str]:
    """Runs `dramakit queue ...`; gives the exit status, what it printed and what it said."""
    out, err = io.StringIO(), io.StringIO()
    status = main(["queue", *argv], out, err)
    return status, out.getvalue(), err.getvalue()


def listed(*argv: str) -> Json:
    """The JSON that `queue list --json` prints for a file."""
    status, out, err = run_queue("list", *argv, "--json")
    assert (status, err) == (0, "")
    parsed: Json = json.loads(out)
    return parsed


def ids(listing: Json) -> list[str]:
    return [each["id"] for each in listing["items"]]


def written(path: Path, text: str) -> Path:
    path.write_bytes(text.encode(ENCODING))
    return path


def contents(path: Path) -> str:
    return path.read_bytes().decode(ENCODING)
