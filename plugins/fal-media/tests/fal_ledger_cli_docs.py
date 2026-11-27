"""What the tests of the ledger and money commands share: one run of a command, rows to read."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

# One runner serves every command test; these tests import it from here.
from fal_cmd_docs import Result as Result
from fal_cmd_docs import document_of as document_of
from fal_cmd_docs import object_at as object_at
from fal_cmd_docs import objects_at as objects_at
from fal_cmd_docs import run as run
from fal_ledger_docs import NOON, event, failed_call, readable_rows
from falkit.ledger import Ledger
from falkit.ledger_cli import LedgerCommand
from falkit.ledger_events import Event

# A damaged line: it is not JSON, so replay fences it off and the guard stops spending.
GARBAGE = b"this is not a row\n"
# A cut-off last row, as a crash in the middle of a write leaves it.
CUT_OFF = b'{"v":1,"kind":"bud'
# Names from fal's answers that could steer a terminal or be mistaken for another text.
ODD_NAMES = ["café", "клип", "\x1b[31m", "\x9b31m", "\u202e"]


def run_export_of_all(command: LedgerCommand, *argv: str) -> Result:
    """`ledger export` that also names every call of the ledger, for the tests of the entries
    themselves: the filter that leaves calls out has its own tests."""
    named = [arg for call in command._ledger().snapshot().entries for arg in ("--call", call)]
    return run(command, *argv, *named)


class RecordingLock:
    """A lock that keeps a diary of when it was taken and given back."""

    def __init__(self) -> None:
        self.diary: list[str] = []

    @contextmanager
    def hold(self) -> Iterator[None]:
        self.diary.append("taken")
        try:
            yield
        finally:
            self.diary.append("given back")


def file_bytes(ledger: Ledger) -> bytes:
    """The ledger file as it is, empty where there is none yet."""
    return ledger.path.read_bytes() if ledger.path.exists() else b""


def rows_of_kind(ledger: Ledger, kind: str) -> list[Event]:
    """The rows of one kind that can be read; a damaged or cut-off line is skipped."""
    return (
        [row for row in readable_rows(ledger.path) if row.kind == kind]
        if ledger.path.exists()
        else []
    )


def strikes(count: int) -> list[Event]:
    """Failures of the kind that point at the sign-in, one after another."""
    return [
        row
        for number in range(count)
        for row in failed_call(f"toolu_{number}", NOON - 100 + number)
    ]


def tripped_breaker(total: float = 50.0) -> list[Event]:
    """A budget and enough failures in a row to open the breaker."""
    return [event("budget", NOON - 3600, total_usd=total), *strikes(3)]


def everything_shown(ledger: Ledger, result: Result) -> str:
    """All the text a run left behind: what it printed and what the ledger file now holds."""
    return result.out + result.err + file_bytes(ledger).decode("utf-8", errors="replace")
