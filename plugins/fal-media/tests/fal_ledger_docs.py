"""Builders of ledger rows and files for the tests of the ledger and the hooks."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from falkit.ledger_entry import Entry
from falkit.ledger_events import (
    Event,
    InvalidEventError,
    build_event,
    decode_event,
    encode_event,
)
from falkit.ledger_file import LockTimeoutError
from falkit.ledger_state import LedgerState
from falkit.request_hash import input_sha256

# Fixtures of the hook tests that put rows or bytes into the ledger file.
PutRows = Callable[..., None]
PutRaw = Callable[[bytes], None]

# Noon UTC of the day the data files were last read, so a test never depends on the local zone.
NOON = datetime(2026, 10, 24, 12, 0, tzinfo=UTC).timestamp()

ENDPOINT = "fal-ai/test/video"
SHA = input_sha256({"prompt": "a quiet street"})
OTHER_SHA = input_sha256({"prompt": "a loud street"})

# The fields each kind of row cannot do without, with values that pass every check.
MINIMAL: Mapping[str, Mapping[str, object]] = {
    "budget": {"total_usd": 50},
    "denied": {"tool": "run_model", "rule": "no_budget", "message": "set a budget first"},
    "reserved": {
        "tool_use_id": "toolu_1",
        "tool": "submit_job",
        "endpoint": ENDPOINT,
        "input_sha256": SHA,
        "usd_reserved": 1.5,
    },
    "pending": {"tool_use_id": "toolu_1"},
    "status": {"tool_use_id": "toolu_1", "status": "in_progress"},
    "completed": {"tool_use_id": "toolu_1"},
    "fetched": {"tool_use_id": "toolu_1", "files": []},
    "verified": {"tool_use_id": "toolu_1"},
    "refused": {
        "tool_use_id": "toolu_1",
        "phase": "result",
        "error": {"kind": "content_policy"},
    },
    "failed": {"tool_use_id": "toolu_1", "phase": "call", "error": {"kind": "server"}},
    "cancelled": {"tool_use_id": "toolu_1"},
    "orphaned": {"tool_use_id": "toolu_1", "reason": "no reply within 180 s"},
    "released": {"tool_use_id": "toolu_1", "reason": "not on the dashboard"},
    "settled": {"tool_use_id": "toolu_1", "usd": 1.2},
    "reviewed": {"tool_use_id": "toolu_1", "file_sha256": SHA, "verdict": "pass"},
    "adopted": {
        "tool_use_id": "toolu_1",
        "plan_id": "demo",
        "step_id": "plate",
        "input_sha256": OTHER_SHA,
        "reason": "wording only",
    },
    "breaker": {"action": "reset"},
    "note": {"topic": "torn_tail"},
}


def event(kind: str, t: float = 1000.0, **fields: object) -> Event:
    """A valid row of the kind, with the given fields over the minimal ones."""
    return build_event(kind, t, {**MINIMAL[kind], **fields})


def budget_row(total: float = 50.0, t: float = NOON - 3600, **fields: object) -> Event:
    """A budget set an hour before the test clock, with the caps given."""
    return event("budget", t, total_usd=total, **fields)


def reserved(tool_use_id: str = "toolu_1", t: float = 100.0, **fields: object) -> Event:
    return event("reserved", t, tool_use_id=tool_use_id, **fields)


def encoded(*events: Event) -> bytes:
    """The rows as the lines of a ledger file."""
    return b"".join(encode_event(row) for row in events)


def state_of(*events: Event) -> LedgerState:
    """The state after the rows were applied in the order given."""
    state = LedgerState()
    for row in events:
        state.apply(row)
    return state


def entry_of(state: LedgerState, tool_use_id: str = "toolu_1") -> Entry:
    found = state.entry(tool_use_id)
    if found is None:
        raise AssertionError(f"the state has no call {tool_use_id}")
    return found


def make_entry(**changes: object) -> Entry:
    """A call as the replay would build it, with the given fields over a plain reservation."""
    base: dict[str, object] = {
        "tool_use_id": "toolu_1",
        "tool": "submit_job",
        "endpoint": ENDPOINT,
        "input_sha256": SHA,
        "usd_reserved": 2.0,
        "started_at": 100.0,
    }
    return Entry(**{**base, **changes})  # type: ignore[arg-type]


class FakeClock:
    """Time that moves only when the test says so."""

    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def utc_day(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).date().isoformat()


def rows_of(path: Path) -> list[Event]:
    """Every row of a ledger file, in order; the file may be absent."""
    return [decode_event(line) for line in path.read_bytes().splitlines()] if path.exists() else []


def readable_rows(path: Path) -> list[Event]:
    """The rows of a ledger file that decode; a damaged line is skipped."""
    rows: list[Event] = []
    for line in path.read_bytes().splitlines():
        try:
            rows.append(decode_event(line))
        except InvalidEventError:
            continue
    return rows


def denied_rules(path: Path) -> list[str]:
    return [row.text("rule") for row in rows_of(path) if row.kind == "denied"]


def failed_call(tool_use_id: str, t: float, kind: str = "auth", phase: str = "call") -> list[Event]:
    """A reservation and the failure that ended it, as the failure hook writes them."""
    return [
        reserved(tool_use_id, t, input_sha256=input_sha256({"prompt": tool_use_id})),
        event("failed", t + 1, tool_use_id=tool_use_id, phase=phase, error={"kind": kind}),
    ]


def refused_call(tool_use_id: str, t: float) -> list[Event]:
    """A reservation and the content refusal that ended it."""
    return [
        reserved(tool_use_id, t, input_sha256=input_sha256({"prompt": tool_use_id})),
        event("refused", t + 1, tool_use_id=tool_use_id),
    ]


class BrokenLock:
    """A lock that nobody can take, as when another hook holds the ledger for too long."""

    @contextmanager
    def hold(self) -> Iterator[None]:
        raise LockTimeoutError("the ledger lock x was held by another process for 5 s")
        yield
