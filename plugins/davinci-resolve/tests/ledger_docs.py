"""Ledger documents for the dvr-manifest bind tests, as the generation ledger exports them."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path

from dvrkit.manifest_bind_ledger import contract_version

Doc = dict[str, object]

LEDGER_ID = "ledger-1"
ENDPOINT = "fal-ai/test/video"
STAMP = "2026-10-19T10:00:00Z"


def ledger_entry(
    tool_use_id: str = "toolu_1",
    state: str = "verified",
    shot_id: str | None = "s1",
    files: Sequence[str | Mapping[str, object]] = (),
    *,
    narration_id: str | None = None,
    cue_id: str | None = None,
    **fields: object,
) -> Doc:
    """One submission; a file is a path, or a whole file object when a test needs its details."""
    entry: Doc = {
        "tool_use_id": tool_use_id,
        "endpoint": ENDPOINT,
        "input_sha256": "0" * 64,
        "state": state,
        "usd_reserved": 0.3,
        "usd_charged": 0.3,
        "started_at": STAMP,
    }
    links = {"shot_id": shot_id, "narration_id": narration_id, "cue_id": cue_id}
    if any(value is not None for value in links.values()):
        entry["links"] = {name: value for name, value in links.items() if value is not None}
    if files:
        entry["files"] = [
            dict(item)
            if isinstance(item, Mapping)
            else {"path": item, "bytes": 1, "sha256": "a" * 64}
            for item in files
        ]
    entry.update(fields)
    return entry


def delivered(path: Path, as_path: str | None = None) -> Doc:
    """The ledger's file object for a clip that is there, with the hash the file really has."""
    data = path.read_bytes()
    return {
        "path": as_path or str(path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def ledger_document(entries: Sequence[object] = (), **fields: object) -> Doc:
    document: Doc = {
        "contract_version": contract_version(),
        "ledger_id": LEDGER_ID,
        "created_at": STAMP,
        "entries": list(entries),
    }
    document.update(fields)
    return document
