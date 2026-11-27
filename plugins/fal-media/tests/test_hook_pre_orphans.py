"""What the guard says to a repeated call once a person has decided the orphan it repeats."""

from __future__ import annotations

import pytest
from fal_hook_docs import VIDEO, input_of, video_call
from fal_ledger_cli_docs import run
from fal_ledger_docs import NOON, PutRows, budget_row, denied_rules
from fal_plan_docs import Call
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.note_cli import NoteCommand
from falkit.orphans_cli import OrphansCommand
from falkit.settle_cli import SettleCommand

REPEAT = video_call(tool_use_id="toolu_new")
FILE = "https://v3.fal.media/files/zebra/clip.mp4"


def billed_ask(charge: str) -> str:
    return (
        f"submit_job on {VIDEO}: up to $2.10 (expected $2.00). An identical call (toolu_old) was "
        f"confirmed as billed at {charge}, but no result of it was recorded. To fetch what was "
        "paid for, record where it is: `falkit note toolu_old --output URL`. Another take costs "
        "up to $2.10."
    )


def silent_take(state: str = "orphaned", age: float = 600.0) -> list[Event]:
    """The request of REPEAT, sent `age` seconds ago, with no reply that any hook saw."""
    call = Call("toolu_old", VIDEO, input_of(REPEAT), state, NOON - age, reserved_usd=2.1)
    return call.rows()


@pytest.fixture
def orphans(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


@pytest.fixture
def settle(ledger: Ledger) -> SettleCommand:
    return SettleCommand(lambda: ledger)


@pytest.fixture
def note(ledger: Ledger) -> NoteCommand:
    return NoteCommand(lambda: ledger)


@pytest.fixture
def orphan(put_rows: PutRows) -> None:
    """A ledger whose only call is an orphan: the request that REPEAT sends again."""
    put_rows(budget_row(), *silent_take())


@pytest.mark.usefixtures("orphan")
class TestBeforeAnyDecision:
    def test_the_orphan_refuses_the_same_request(self, guard: PreGuard) -> None:
        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_orphaned")


@pytest.mark.usefixtures("orphan")
class TestOrphanConfirmedBilled:
    def test_the_same_request_is_asked_about_like_a_finished_take(
        self, guard: PreGuard, orphans: OrphansCommand
    ) -> None:
        run(orphans, "--billed", "toolu_old")

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_billed")
        assert verdict.reason == billed_ask("$2.10")

    def test_the_question_holds_the_worst_case_and_is_no_refusal(
        self, guard: PreGuard, ledger: Ledger, orphans: OrphansCommand
    ) -> None:
        run(orphans, "--billed", "toolu_old")

        guard.judge(REPEAT)

        entries = ledger.snapshot().entries
        assert list(entries) == ["toolu_old", "toolu_new"]
        assert (entries["toolu_new"].usd_reserved, entries["toolu_new"].asked) == (2.1, True)
        assert denied_rules(ledger.path) == []

    def test_the_charge_told_is_the_one_a_person_set_from_the_dashboard(
        self, guard: PreGuard, settle: SettleCommand
    ) -> None:
        run(settle, "toolu_old", "--usd", "1.75")

        assert guard.judge(REPEAT).reason == billed_ask("$1.75")

    def test_the_result_noted_by_hand_makes_it_the_question_for_a_finished_take(
        self, guard: PreGuard, orphans: OrphansCommand, note: NoteCommand
    ) -> None:
        run(orphans, "--billed", "toolu_old")
        run(note, "toolu_old", "--output", FILE)

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_finished")

    def test_the_request_id_noted_by_hand_makes_it_a_job_to_poll(
        self, guard: PreGuard, orphans: OrphansCommand, note: NoteCommand
    ) -> None:
        run(orphans, "--billed", "toolu_old")
        run(note, "toolu_old", "--request-id", "req-9")

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")
        assert "already in flight as req-9." in verdict.reason


@pytest.mark.usefixtures("orphan")
class TestOrphanReleased:
    def test_the_same_request_runs_again_without_a_question(
        self, guard: PreGuard, orphans: OrphansCommand
    ) -> None:
        run(orphans, "--release", "toolu_old", "--reason", "not on the dashboard")

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")

    def test_a_charge_settled_at_nothing_has_the_same_effect(
        self, guard: PreGuard, settle: SettleCommand
    ) -> None:
        run(settle, "toolu_old", "--usd", "0")

        assert guard.judge(REPEAT).decision == "allow"


class TestReservationNobodyAnswered:
    def test_one_that_a_person_found_billed_is_asked_about_too(
        self, guard: PreGuard, orphans: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *silent_take("reserved", age=900))
        run(orphans, "--billed", "toolu_old")

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_billed")

    def test_one_still_within_its_time_stays_a_call_in_flight_whatever_its_charge(
        self, guard: PreGuard, settle: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *silent_take("reserved", age=60))
        run(settle, "toolu_old", "--usd", "2.1")

        verdict = guard.judge(REPEAT)

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")
