"""Finding a call by either of its ids, listing the calls no hook answered, naming a day."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_ledger_docs import ENDPOINT, FakeClock, PutRows, event, reserved, state_of, utc_day
from fal_plan_docs import CALL_STATES, Call
from fal_plan_docs import rows_of as rows_of_calls
from falkit.config import RESERVATION_TTL_SECONDS
from falkit.fetch_probe import Probe
from falkit.fetch_record import FetchRecorder, NotFetchableError
from falkit.ledger import Ledger
from falkit.ledger_entry import Entry
from falkit.ledger_state import LedgerState
from falkit.settle import Settlement

PAYLOAD = {"prompt": "a quiet street"}
STARTED = 100.0
LONG_AFTER = STARTED + 10 * RESERVATION_TTL_SECONDS


class NoPricer:
    """Stands in for the pricer: finding the links of a call must not need a price."""

    def settle(self, endpoint: str, probes: Sequence[Probe], reserved_usd: float) -> Settlement:
        raise AssertionError("planning a fetch priced a call")


def call_in(
    state_name: str,
    tool_use_id: str = "toolu_1",
    started: float = STARTED,
    prompt: str = "a quiet street",
) -> Call:
    return Call(tool_use_id, ENDPOINT, {"prompt": prompt}, state=state_name, started=started)


def state_with(*calls: Call) -> LedgerState:
    return state_of(*rows_of_calls(*calls))


def ids(entries: Sequence[Entry]) -> list[str]:
    return [entry.tool_use_id for entry in entries]


class TestFind:
    @pytest.mark.parametrize("call", ["toolu_1", "req-toolu_1"], ids=["tool_use_id", "request id"])
    def test_a_call_is_found_by_either_of_its_ids(self, call: str) -> None:
        found = state_with(call_in("pending")).find(call)

        assert found is not None
        assert found.tool_use_id == "toolu_1"

    @pytest.mark.parametrize("call", ["", " ", "nothing", "toolu_1 ", "TOOLU_1"])
    def test_an_id_that_names_no_call_finds_nothing(self, call: str) -> None:
        assert state_with(call_in("pending")).find(call) is None

    def test_the_tool_use_id_wins_over_a_request_id_of_the_same_text(self) -> None:
        state = state_of(
            reserved("toolu_1", 100.0),
            event("pending", 101.0, tool_use_id="toolu_1", request_id="req-1"),
            reserved("toolu_2", 102.0, input_sha256="b" * 64),
            event("pending", 103.0, tool_use_id="toolu_2", request_id="toolu_1"),
        )

        found = state.find("toolu_1")

        assert found is not None
        assert found.tool_use_id == "toolu_1"

    @pytest.mark.parametrize("call", ["toolu_1", "req-toolu_1"], ids=["tool_use_id", "request id"])
    def test_it_finds_the_call_that_fetch_plans_for(
        self, ledger: Ledger, put_rows: PutRows, call: str
    ) -> None:
        put_rows(*rows_of_calls(call_in("completed")))

        planned = FetchRecorder(ledger, NoPricer()).plan(call)

        assert planned.entry == ledger.snapshot().find(call)

    def test_it_finds_nothing_where_fetch_finds_nothing(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of_calls(call_in("completed")))

        with pytest.raises(NotFetchableError):
            FetchRecorder(ledger, NoPricer()).plan("unknown")
        assert ledger.snapshot().find("unknown") is None


class TestOrphans:
    def test_a_call_marked_orphaned_is_one(self) -> None:
        assert ids(state_with(call_in("orphaned")).orphans(STARTED)) == ["toolu_1"]

    def test_a_reservation_of_exactly_the_time_limit_is_one(self) -> None:
        state = state_with(call_in("reserved"))

        assert ids(state.orphans(STARTED + RESERVATION_TTL_SECONDS)) == ["toolu_1"]

    def test_a_reservation_a_moment_younger_than_the_limit_is_not(self) -> None:
        state = state_with(call_in("reserved"))

        assert state.orphans(STARTED + RESERVATION_TTL_SECONDS - 0.001) == ()

    @pytest.mark.parametrize(
        "state_name", [name for name in CALL_STATES if name not in ("orphaned", "reserved")]
    )
    def test_a_call_that_got_a_reply_or_was_closed_is_never_one(self, state_name: str) -> None:
        assert state_with(call_in(state_name)).orphans(LONG_AFTER) == ()

    def test_the_calls_come_in_the_order_they_were_reserved(self) -> None:
        state = state_with(
            call_in("orphaned", "toolu_b", started=200.0, prompt="b"),
            call_in("reserved", "toolu_a", started=100.0, prompt="a"),
        )

        assert ids(state.orphans(LONG_AFTER)) == ["toolu_b", "toolu_a"]

    def test_expiring_the_reservations_marks_exactly_the_ones_it_listed_as_waiting(
        self, ledger: Ledger, put_rows: PutRows, clock: FakeClock
    ) -> None:
        put_rows(*rows_of_calls(call_in("reserved", started=clock.now - 1000)))

        with ledger.locked() as session:
            waiting = ids(session.state.orphans(session.now()))
            expired = session.expire_reservations()
            after = ids(session.state.orphans(session.now()))

        assert (waiting, list(expired), after) == (["toolu_1"], ["toolu_1"], ["toolu_1"])


class TestDayOfASession:
    def test_it_uses_the_calendar_of_the_ledger(self, fal_home: Path) -> None:
        ledger = Ledger(fal_home, clock=FakeClock(0.0), day_of=lambda seconds: f"day-{seconds:g}")

        with ledger.locked() as session:
            assert session.day_of(7.5) == "day-7.5"

    def test_it_agrees_with_today_at_the_moment_of_the_clock(self, fal_home: Path) -> None:
        ledger = Ledger(fal_home, clock=FakeClock(1_000_000.0), day_of=utc_day)

        with ledger.locked() as session:
            assert session.day_of(session.now()) == session.today()
