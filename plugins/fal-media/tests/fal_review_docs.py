"""Builders for the tests of `falkit review`: a fetched call with files, and the texts judged."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fal_ledger_docs import event, reserved
from falkit.ledger_events import Event

PICTURE = b"a night market: six stalls under a string of lanterns"
OTHER_PICTURE = b"the same market with the lanterns gone"
FLOATING = "the counter of the left stall floats above the ground"
SECRET = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fetched_rows(*files: Path, tool_use_id: str = "toolu_1") -> list[Event]:
    """A call that was fetched and checked, with these files recorded as `fetch` records them."""
    records = [
        {
            "path": str(file),
            "name": file.name,
            "bytes": file.stat().st_size,
            "sha256": digest(file.read_bytes()),
        }
        for file in files
    ]
    return [
        reserved(tool_use_id, 100.0, usd_reserved=2.0),
        event("pending", 101.0, tool_use_id=tool_use_id, request_id=f"req-{tool_use_id}"),
        event("fetched", 102.0, tool_use_id=tool_use_id, files=records),
        event("verified", 103.0, tool_use_id=tool_use_id, usd_charged=1.0),
    ]
