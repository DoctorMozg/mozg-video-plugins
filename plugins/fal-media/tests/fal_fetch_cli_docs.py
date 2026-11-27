"""Builders for the tests of what a fetch writes into the ledger."""

from __future__ import annotations

from pathlib import Path

from fal_fetch_docs import CLIP_PROBE, CLIP_URL
from fal_ledger_docs import entry_of as state_entry
from fal_ledger_docs import event, reserved, rows_of
from falkit.fetch import Fetched
from falkit.ledger import Ledger
from falkit.ledger_entry import Entry
from falkit.ledger_events import Event

SHA = "a" * 64
OTHER_SHA = "b" * 64


def link(url: str, path: str = "video.url") -> dict[str, str]:
    return {"path": path, "url": url}


def finished(
    *urls: str, tool_use_id: str = "toolu_1", request_id: str = "req-1", **reservation: object
) -> list[Event]:
    """A call that completed with these result links; the reservation takes the given fields."""
    return [
        reserved(tool_use_id, **reservation),  # type: ignore[arg-type]
        event("pending", tool_use_id=tool_use_id, request_id=request_id),
        event("completed", tool_use_id=tool_use_id, urls=[link(url) for url in urls]),
    ]


def fetched_file(
    directory: Path, url: str = CLIP_URL, name: str = "call.mp4", sha: str = SHA
) -> Fetched:
    return Fetched(url, directory / name, 1234, sha, "video/mp4", CLIP_PROBE)


def kinds(ledger: Ledger) -> list[str]:
    return [row.kind for row in rows_of(ledger.path)]


def entry_of(ledger: Ledger) -> Entry:
    return state_entry(ledger.snapshot())
