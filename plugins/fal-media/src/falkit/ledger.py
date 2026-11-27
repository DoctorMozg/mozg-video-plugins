"""The ledger of billable calls: one file per user, one lock, rows added and read back."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from falkit.clock import Clock
from falkit.config import (
    CHECKPOINT_NAME,
    LEDGER_NAME,
    LOCK_NAME,
    RESERVATION_TTL_SECONDS,
    data_home,
)
from falkit.ledger_checkpoint import Checkpoint
from falkit.ledger_entry import DamagedLine
from falkit.ledger_events import Event, build_event, encode_event
from falkit.ledger_file import FileLock, LedgerFile, LedgerLock
from falkit.ledger_money import DayOf, Spend, local_day, spend_of
from falkit.ledger_state import LedgerState
from falkit.validate import require_text

LOG = logging.getLogger(__name__)


class LedgerSession:
    """The ledger while its lock is held: the state at that moment, and the way to add rows."""

    def __init__(self, file: LedgerFile, state: LedgerState, clock: Clock, day_of: DayOf) -> None:
        self._file = file
        self._state = state
        self._clock = clock
        self._day_of = day_of

    @property
    def state(self) -> LedgerState:
        return self._state

    def now(self) -> float:
        return self._clock()

    def today(self) -> str:
        return self._day_of(self._clock())

    def day_of(self, seconds: float) -> str:
        """The calendar day of a moment, by the rule that splits the budget into days."""
        return self._day_of(seconds)

    def spend(self) -> Spend:
        """What the calls cost so far inside the budget window, and today."""
        return spend_of(self._state, self.today(), self._day_of)

    def append(self, kind: str, **fields: object) -> Event:
        """Checks a row, writes it, and only then takes it into the state."""
        event = build_event(kind, self._clock(), fields)
        data = encode_event(event)
        fragment = self._state.torn_tail
        if fragment is None:
            self._file.append(data)
        else:
            LOG.warning("closing a cut-off row of %d bytes before the next row", fragment.length)
            note = self._torn_tail_note(event.t, fragment)
            # The note shares the write with the row, so one never lands without the other.
            self._file.append(encode_event(note) + data)
            self._state.close_torn_tail()
            self._state.apply(note)
        self._state.apply(event)
        return event

    def expire_reservations(self) -> tuple[str, ...]:
        """Turns reservations that no hook answered in time into orphans; they stay counted."""
        stale = [
            entry.tool_use_id
            for entry in self._state.orphans(self._clock())
            if entry.state == "reserved"
        ]
        for tool_use_id in stale:
            self.append(
                "orphaned",
                tool_use_id=tool_use_id,
                reason=f"no reply from the hooks within {RESERVATION_TTL_SECONDS:g} s",
            )
        if stale:
            LOG.warning("%d reservation(s) got no reply and now count as billed", len(stale))
        return tuple(stale)

    @staticmethod
    def _torn_tail_note(t: float, fragment: DamagedLine) -> Event:
        return build_event(
            "note",
            t,
            {
                "topic": "torn_tail",
                "text": "a cut-off row was closed with a newline before the next row",
                "sha256": fragment.sha256,
                "bytes": fragment.length,
            },
        )


class Ledger:
    """The ledger file of one user and the lock that keeps its writers in line."""

    def __init__(
        self,
        home: Path,
        clock: Clock = time.time,
        lock: LedgerLock | None = None,
        day_of: DayOf = local_day,
    ) -> None:
        self._file = LedgerFile(home / LEDGER_NAME)
        self._checkpoint = Checkpoint(home / CHECKPOINT_NAME)
        self._lock: LedgerLock = lock if lock is not None else FileLock(home / LOCK_NAME)
        self._clock = clock
        self._day_of = day_of

    @classmethod
    def at_default_home(cls) -> Ledger:
        """The ledger that the hooks and the commands share."""
        return cls(data_home())

    @property
    def path(self) -> Path:
        return self._file.path

    @contextmanager
    def locked(self) -> Iterator[LedgerSession]:
        """Holds the lock, reads the ledger, and lets the block decide and add rows."""
        with self._lock.hold():
            state = self._checkpoint.state_of(self._file.read())
            yield LedgerSession(self._file, state, self._clock, self._day_of)

    def snapshot(self) -> LedgerState:
        """The state at one moment, read under the lock so no row is half written."""
        with self.locked() as session:
            return session.state

    def may_name_session(self, session_id: str) -> bool:
        """False only when no row carries the session, seen in the bytes without lock or replay."""
        require_text(session_id, "session_id")
        # encode_event writes compact ASCII JSON, so the field takes this one form in every row.
        written = b'"session":' + json.dumps(session_id).encode("ascii")
        # Rows are only appended, so a read without the lock sees every row written before it.
        return written in self._file.read()


# A command takes this instead of a ledger, so a wrong option fails before any file is opened.
LedgerFactory = Callable[[], Ledger]
