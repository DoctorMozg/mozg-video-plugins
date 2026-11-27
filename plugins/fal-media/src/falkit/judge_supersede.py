"""A second record of a file: the earlier one stays beside it under a name nobody holds."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from falkit.ledger_cli_write import Refusal
from falkit.ledger_export_file import write_new
from falkit.text import clipped

LOG = logging.getLogger(__name__)

FLAG = "--supersede"
# The reason travels in the record and in a journal row, so it is kept to a short line.
REASON_CHARS = 300


@dataclass(frozen=True)
class Supersede:
    """Why a record is filed again, and the name the earlier one is kept under."""

    reason: str
    kept: Path


def require_reason(text: str) -> str:
    """The reason as one clipped line; a record is not replaced without saying why."""
    if not text.strip():
        raise ValueError(f"{FLAG} needs a reason: say what was wrong with the earlier record")
    return clipped(text, REASON_CHARS)


def superseded_path(file: Path, number: int) -> Path:
    """`plate-t1.png` keeps its first replaced record as `plate-t1.png.judge.superseded-1.json`."""
    if number < 1:
        raise ValueError(f"the number of a superseded record starts at 1, got {number}")
    return file.with_name(f"{file.name}.judge.superseded-{number}.json")


def _next_free(file: Path) -> Path:
    number = 1
    while superseded_path(file, number).exists():
        number += 1
    return superseded_path(file, number)


def plan_supersede(file: Path, record: Path, reason: str | None) -> Supersede | None:
    """None for a first record; a second one needs `--supersede REASON` and keeps the first."""
    exists = record.exists()
    if reason is None:
        if exists:
            raise Refusal(
                f"{record} already exists and is never replaced; if the sheet or the answer was "
                f"wrong, record again with {FLAG} REASON, which keeps it as "
                f"{_next_free(file).name}"
            )
        return None
    cleaned = require_reason(reason)
    if not exists:
        raise Refusal(
            f"nothing to supersede: {record.name} does not exist yet; record without {FLAG}"
        )
    return Supersede(cleaned, _next_free(file))


def _keep_earlier(record: Path, kept: Path) -> None:
    """A moved file replaces a name only after that name was taken here, never someone's file."""
    try:
        with kept.open("x"):
            pass
    except FileExistsError as error:
        raise Refusal(f"{kept.name} was taken meanwhile; run the command again") from error
    try:
        os.replace(record, kept)
    except OSError:
        kept.unlink(missing_ok=True)
        raise


def replace_record(record: Path, text: str, earlier: Supersede) -> None:
    """Keeps the earlier record, then writes the new one; a failed write puts the earlier back."""
    _keep_earlier(record, earlier.kept)
    LOG.info("kept the earlier %s as %s: %s", record.name, earlier.kept.name, earlier.reason)
    try:
        write_new(record, text)
    except OSError:
        LOG.warning("the new %s was not written, so the earlier record goes back", record.name)
        os.replace(earlier.kept, record)
        raise
