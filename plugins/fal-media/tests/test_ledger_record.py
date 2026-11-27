"""The folded ledger kept as plain JSON: read back and fed the rest, it is the full replay."""

from __future__ import annotations

import hashlib
import json

import pytest
from fal_ledger_docs import NOON, SHA, budget_row, encoded, event, make_entry, reserved
from falkit.file_review import Review
from falkit.flagged import Flagged
from falkit.ledger_entry import OutputUrl
from falkit.ledger_events import Event
from falkit.ledger_record import ENTRY_FIELDS, RecordError, entry_of, entry_record
from falkit.ledger_state import LedgerState, split_rows
from falkit.strict_json import loads_strict

GARBAGE = b'{"kind": "reserved", "t": 1\n'
FILE = {"path": "out/a.png", "sha256": SHA, "bytes": 10, "probe": {"width": 64, "streams": [1]}}
FLAGGED_ERROR = {"kind": "content_policy", "loc": ["body", "prompt", 0], "categories": ["x"]}
ALLOWED = {"allow_usd": 6.0, "allow_tries": 5, "allow_until": "2026-10-30", "allow_reason": "go"}


def rows(*events: Event) -> bytes:
    return encoded(*events)


def call(tool_use_id: str, t: float, **fields: object) -> Event:
    return reserved(tool_use_id, t, input_sha256=SHA, **fields)


def varied_ledger() -> bytes:
    """Rows of every kind the state keeps something of, with damage, blank lines and anomalies."""
    first = rows(
        budget_row(40.0, t=NOON - 7200, daily_usd=10.0, since="2026-10-01", **ALLOWED),
        call("t1", NOON - 100, cwd="/films/a", session="s1", marker="shot-a1"),
        event("pending", NOON - 99, tool_use_id="t1", request_id="req-1"),
        event("status", NOON - 98, tool_use_id="t1", status="in_progress"),
        event(
            "completed",
            NOON - 97,
            tool_use_id="t1",
            urls=[{"path": "video", "url": "https://f/v.mp4"}, {"path": "x", "url": "https://f/p"}],
        ),
        event("fetched", NOON - 96, tool_use_id="t1", files=[FILE]),
        event("verified", NOON - 95, tool_use_id="t1", usd_charged=1.25, files=[FILE]),
        event("reviewed", NOON - 94, tool_use_id="t1", file_sha256=SHA, verdict="redo", reason="r"),
    )
    second = rows(
        call("t2", NOON - 90, asked=True),
        event("refused", NOON - 89, tool_use_id="t2", phase="result", error=FLAGGED_ERROR),
        call("t3", NOON - 80),
        event("failed", NOON - 79, tool_use_id="t3", phase="call", error={"kind": "auth"}),
        call("t4", NOON - 70, late=True),
        event("orphaned", NOON - 69, tool_use_id="t4", reason="no reply"),
        event("settled", NOON - 68, tool_use_id="t4", usd=0.5, reason="seen on fal"),
        call("t5", NOON - 60),
        event("released", NOON - 59, tool_use_id="t5", reason="ended", at_session_end=True),
        call("t6", NOON - 50),
        event("cancelled", NOON - 49, tool_use_id="t6", request_id="req-6"),
        event("adopted", NOON - 48, tool_use_id="t1", plan_id="p", step_id="s", fix_step="f"),
        event("adopted", NOON - 47, tool_use_id="t1", plan_id="p", step_id="s"),
        event("verified", NOON - 46, tool_use_id="ghost"),
        event("breaker", NOON - 45, reason="signed in again"),
        event("denied", NOON - 44),
    )
    third = rows(
        event(
            "note", NOON - 30, topic="torn_tail", sha256=hashlib.sha256(GARBAGE[:-1]).hexdigest()
        ),
        event("note", NOON - 20, topic="recorded_by_hand", entry="t6", request_id="req-6b"),
        call("t7", NOON - 10),
    )
    return first + b"\n" + GARBAGE + second + b"not a row\n" + third + b'{"kind": "pen'


def boundaries(data: bytes) -> list[int]:
    """Each offset just after a newline, and the start: every place a checkpoint may stand."""
    return [0, *(index + 1 for index, byte in enumerate(data) if byte == ord("\n"))]


def kept(state: LedgerState) -> dict[str, object]:
    """Everything the state holds, the row handlers aside."""
    return {name: value for name, value in vars(state).items() if name != "_handlers"}


def changed(name: str, value: object) -> list[object]:
    """The record of a plain call with one field written differently."""
    record = entry_record(make_entry())
    record[ENTRY_FIELDS.index(name)] = value
    return record


def through_json(state: LedgerState) -> LedgerState:
    text = json.dumps(state.as_record(), ensure_ascii=False, allow_nan=False)
    return LedgerState.from_record(loads_strict(text))


def resumed(data: bytes, offset: int) -> LedgerState:
    """The state of the rows before `offset`, kept as JSON, then fed what follows."""
    before = LedgerState()
    lines = before.read_rows(data[:offset], 0)
    state = through_json(before)
    rest, tail = split_rows(data[offset:])
    state.read_cut_off(tail, state.read_rows(rest, lines) + 1)
    return state


class TestReadingOnFromAKeptState:
    def test_the_ledger_has_what_this_test_means_to_cover(self) -> None:
        full = LedgerState.replay(varied_ledger())

        assert (len(full.damaged), len(full.torn_closed), len(full.anomalies)) == (1, 1, 3)
        assert full.torn_tail is not None
        assert full.budget is not None
        assert full.budget.allowance is not None
        assert full.adoptions_of("p", "s")
        assert full.entry("t1").reviews  # type: ignore[union-attr]
        assert full.entry("t2").error_flagged is not None  # type: ignore[union-attr]

    def test_every_place_a_checkpoint_may_stand_gives_the_full_replay(self) -> None:
        data = varied_ledger()
        full = kept(LedgerState.replay(data))

        for offset in boundaries(data):
            assert kept(resumed(data, offset)) == full, f"offset {offset}"

    def test_an_empty_ledger_reads_back_empty(self) -> None:
        assert kept(through_json(LedgerState())) == kept(LedgerState())


class TestAnEntry:
    def test_every_field_comes_back_as_it_was(self) -> None:
        entry = make_entry(
            state="refused",
            ended_at=NOON,
            request_id="req",
            marker="m",
            late=True,
            urls=(OutputUrl("video", "https://f/v.mp4"),),
            files=(FILE,),
            reviews=(Review(SHA, "redo", "too dark"), Review("1" * 64, "pass")),
            error_flagged=Flagged(("body", 0), ("violence",)),
            settled_usd=0.0,
            released_unchecked=True,
        )

        record = loads_strict(json.dumps(entry_record(entry)))

        assert entry_of(record) == entry

    @pytest.mark.parametrize(
        "broken",
        [
            "not a list",
            [None] * (len(ENTRY_FIELDS) - 1),
            changed("state", "lost"),
            changed("urls", ["ab"]),
            changed("files", ["out/a.png"]),
            changed("reviews", [[SHA, "redo"]]),
        ],
    )
    def test_a_record_of_another_shape_is_refused(self, broken: object) -> None:
        with pytest.raises(RecordError):
            entry_of(broken)


class TestRefusals:
    def test_a_state_with_a_cut_off_row_is_not_kept(self) -> None:
        state = LedgerState.replay(b'{"kind": "res')

        with pytest.raises(ValueError, match="cut-off row"):
            state.as_record()

    def test_rows_must_end_with_a_newline(self) -> None:
        with pytest.raises(ValueError, match="newline"):
            LedgerState().read_rows(rows(budget_row())[:-1], 0)

    @pytest.mark.parametrize(
        "change",
        [
            {"entry_fields": [*ENTRY_FIELDS, "new_field"]},
            {"entries": [["too", "short"]]},
            {"budget": [1.0]},
            {"by_input": [["endpoint", "sha"]]},
            {"breaker_streak": "two"},
        ],
    )
    def test_a_record_of_another_shape_is_refused(self, change: dict[str, object]) -> None:
        record = LedgerState.replay(rows(budget_row(), call("t1", NOON))).as_record()

        with pytest.raises(RecordError):
            LedgerState.from_record({**record, **change})

    @pytest.mark.parametrize("record", [None, [], "state"])
    def test_a_record_that_is_no_object_is_refused(self, record: object) -> None:
        with pytest.raises(RecordError, match="must be an object"):
            LedgerState.from_record(record)

    def test_a_record_missing_a_part_is_refused(self) -> None:
        record = LedgerState().as_record()
        del record["anomalies"]

        with pytest.raises(RecordError, match="anomalies"):
            LedgerState.from_record(record)
