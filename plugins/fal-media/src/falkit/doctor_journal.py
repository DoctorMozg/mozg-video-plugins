"""The doctor's look at the generation journal: whether every line of it reads, and its tag list."""

from __future__ import annotations

import logging

from falkit.doctor_finding import Finding, ok, warn
from falkit.journal_store import Journal, JournalRead
from falkit.journal_tags import JournalTagError, shipped_tags
from falkit.ledger_file import LedgerStorageError
from falkit.text import clipped, one_line

LOG = logging.getLogger(__name__)

_NOTE_CHARS = 120
_ERROR_CHARS = 200
_DAMAGED_FIX = (
    "falkit does not edit the journal: copy the file, then repair or remove each bad line by "
    "hand. A bad line is skipped, so `falkit journal list` shows less than was recorded; the "
    "guard and the ledger do not depend on it"
)
_UNREADABLE_FIX = (
    "make it a file that you can read. Until then no call is kept in the journal and "
    "`falkit journal` cannot show any; the guard and the ledger do not depend on it"
)
_TAGS_FIX = (
    "reinstall the plugin: data/journal_tags.json ships with it, and `falkit review --tag` "
    "refuses every tag while it cannot be read"
)


def _damage(read: JournalRead) -> str:
    found: list[str] = []
    if read.damaged:
        first = clipped(read.damaged[0], _NOTE_CHARS)
        found.append(f"{len(read.damaged)} damaged line(s), the first is {first}")
    if read.torn_tail is not None:
        found.append(f"a cut-off last row, {clipped(read.torn_tail, _NOTE_CHARS)}")
    return " and ".join(found)


def _held(read: JournalRead) -> str:
    if not read.rows:
        return "no rows yet"
    kinds = [row.kind for row in read.rows]
    counts = ", ".join(f"{kinds.count(kind)} {kind}" for kind in ("sent", "outcome", "verdict"))
    return f"{len(read.rows)} row(s) ({counts}), none damaged"


def journal_finding(journal: Journal) -> Finding:
    """Reads the file as `falkit journal` does, so a bad line shows before a reader trips on it."""
    if not isinstance(journal, Journal):
        raise ValueError(f"journal must be a Journal, got {type(journal).__name__}")
    shown = one_line(str(journal.path))
    try:
        # No lock and no folder made: a missing file is an empty one, and no finding.
        read = journal.read()
    except LedgerStorageError as error:
        LOG.warning("the journal cannot be read: %s", error)
        return warn("journal", clipped(str(error), _ERROR_CHARS), _UNREADABLE_FIX)
    try:
        shipped_tags()
    except JournalTagError as error:
        LOG.warning("the journal tag list cannot be read: %s", error)
        said = clipped(str(error), _ERROR_CHARS)
        return warn("journal", f"{shown} is readable, but its tag list is not: {said}", _TAGS_FIX)
    if not read.intact:
        return warn("journal", f"{shown} has {_damage(read)}", _DAMAGED_FIX)
    return ok("journal", f"{shown} has {_held(read)}")
