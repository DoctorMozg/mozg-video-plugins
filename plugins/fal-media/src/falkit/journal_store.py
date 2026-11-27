"""The journal file in the fal-media home: rows added under a lock, read back whole."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from falkit.clock import Clock
from falkit.config import JOURNAL_LOCK_NAME, JOURNAL_NAME, data_home
from falkit.journal_fields import JournalRowError
from falkit.journal_rows import Head, Row, decode_row, encode_row
from falkit.ledger_file import FileLock, LedgerFile, LedgerLock
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

WHAT = "journal"


@dataclass(frozen=True)
class JournalRead:
    """Every readable row, oldest first, and what could not be read."""

    rows: tuple[Row, ...] = ()
    # Each is "line N: why", the line counted from 1; the cut-off last row has its own field.
    damaged: tuple[str, ...] = ()
    torn_tail: str | None = None

    @property
    def intact(self) -> bool:
        return not self.damaged and self.torn_tail is None


def parse_journal(data: bytes) -> JournalRead:
    """Reads the whole file; a bad line is noted and skipped, so no row around it is lost."""
    if not isinstance(data, bytes):
        raise ValueError(f"data must be bytes, got {type(data).__name__}")
    lines = data.split(b"\n")
    # The last piece is empty when the file ends with a newline, else it may be a cut-off row.
    tail = lines.pop()
    rows: list[Row] = []
    damaged: list[str] = []
    torn_tail: str | None = None
    for number, raw in enumerate([*lines, tail], start=1):
        if not raw.strip():
            continue
        try:
            rows.append(decode_row(raw))
        except JournalRowError as error:
            note = f"line {number}: {clipped(str(error))}"
            if number > len(lines):
                torn_tail = note
            else:
                damaged.append(note)
    return JournalRead(tuple(rows), tuple(damaged), torn_tail)


class Journal:
    """The journal of one user: one file for every film, and the lock that guards its writes."""

    def __init__(
        self,
        home: Path,
        clock: Clock = time.time,
        lock: LedgerLock | None = None,
    ) -> None:
        if not isinstance(home, Path):
            raise ValueError(f"home must be a Path, got {quoted(home)}")
        self._file = LedgerFile(home / JOURNAL_NAME, what=WHAT)
        self._lock = lock if lock is not None else FileLock(home / JOURNAL_LOCK_NAME, what=WHAT)
        self._clock = clock

    @classmethod
    def at_default_home(cls) -> Journal:
        """The journal that the hooks and the commands share."""
        return cls(data_home())

    @classmethod
    def with_wait(cls, home: Path, seconds: float) -> Journal:
        """A journal whose lock waits `seconds` at most, for a hook that has little time."""
        return cls(home, lock=FileLock(home / JOURNAL_LOCK_NAME, timeout=seconds, what=WHAT))

    @property
    def path(self) -> Path:
        return self._file.path

    def read(self) -> JournalRead:
        """The rows as they are; no lock is taken, as a row is written whole in one call."""
        found = parse_journal(self._file.read())
        if not found.intact:
            LOG.warning(
                "%s has %d damaged line(s)%s",
                self._file.path,
                len(found.damaged),
                " and a cut-off row" if found.torn_tail is not None else "",
            )
        return found

    def add(self, kind: str, head: Head, fields: Mapping[str, object]) -> Row:
        """Checks a row, then writes it; no row is ever changed or removed afterwards."""
        row = Row(kind, self._clock(), head, fields)
        data = encode_row(row)
        with self._lock.hold():
            self._file.append(data)
        LOG.info("journal: %s row for %s", kind, head.call)
        return row


# A command takes this instead of the journal, so a wrong option fails before any file is opened.
JournalFactory = Callable[[], Journal]
