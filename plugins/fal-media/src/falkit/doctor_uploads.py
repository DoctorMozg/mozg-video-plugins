"""The doctor's look at the upload records: whether every line of uploads.jsonl reads."""

from __future__ import annotations

import logging

from falkit.doctor_finding import Finding, ok, warn
from falkit.ledger_file import LedgerStorageError
from falkit.text import clipped, one_line
from falkit.upload_records import Records, UploadRecords

LOG = logging.getLogger(__name__)

_NOTE_CHARS = 120
_ERROR_CHARS = 200
# Both fixes say what the damage costs: the guard denies nothing, but the plans and prices go wrong.
_DAMAGED_FIX = (
    "falkit does not edit the records: copy the file, then repair or remove each bad line by "
    "hand (the next upload only ends a cut-off row with a newline, it does not mend it). Until "
    "then a file on a bad line looks not uploaded, so uploading it again gives its request a new "
    "input, and every reference video is priced at the vendor's limit"
)
_UNREADABLE_FIX = (
    "make it a file that you can read. Until then a plan that names local media stops with this "
    "error, and every reference video is priced at the vendor's limit"
)


def _damage(records: Records) -> str:
    """Which line is the first to break and why, and which last row was cut off."""
    found: list[str] = []
    if records.damaged:
        first = clipped(records.damaged[0], _NOTE_CHARS)
        found.append(f"{len(records.damaged)} damaged line(s), the first is {first}")
    if records.torn_tail is not None:
        found.append(f"a cut-off last row, {clipped(records.torn_tail, _NOTE_CHARS)}")
    return " and ".join(found)


def _held(records: Records) -> str:
    count = len(records.uploads) + len(records.prepared)
    return "no records yet" if count == 0 else f"{count} record(s), none damaged"


def uploads_finding(uploads: UploadRecords) -> Finding:
    """Reads the file as a plan command does, so a bad line shows before one of them trips on it."""
    if not isinstance(uploads, UploadRecords):
        raise ValueError(f"uploads must be UploadRecords, got {type(uploads).__name__}")
    shown = one_line(str(uploads.path))
    try:
        # No lock and no folder made: a missing file is an empty one, and no finding.
        records = uploads.read()
    except LedgerStorageError as error:
        LOG.warning("the upload records cannot be read: %s", error)
        return warn("uploads", clipped(str(error), _ERROR_CHARS), _UNREADABLE_FIX)
    if not records.intact:
        return warn("uploads", f"{shown} has {_damage(records)}", _DAMAGED_FIX)
    return ok("uploads", f"{shown} has {_held(records)}")
