"""A question to the person is put after its worst case is held, and the hold has an end."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import NamedTuple

import pytest
from fal_hook_docs import TODAY, VIDEO, GuardOn, input_of, video_call
from fal_ledger_cli_docs import run
from fal_ledger_docs import (
    NOON,
    FakeClock,
    PutRows,
    budget_row,
    denied_rules,
    event,
    rows_of,
)
from fal_plan_docs import Call
from falkit.estimate_core import usd
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import LedgerFile, LedgerStorageError
from falkit.orphans_cli import OrphansCommand
from falkit.request_hash import input_sha256

LOGGER = "falkit.hook_pre"
FIRST = video_call(tool_use_id="toolu_1")
PAYLOAD = input_of(FIRST)
# An orphan that a person found paid for on the dashboard, with no result recorded.
BILLED_ORPHAN = [
    *Call("toolu_old", VIDEO, PAYLOAD, "orphaned", NOON - 600, reserved_usd=2.1).rows(),
    event("settled", NOON - 300, tool_use_id="toolu_old", usd=2.1),
]
FINISHED = Call("toolu_old", VIDEO, PAYLOAD, "fetched").rows()
REFUSED = Call("toolu_old", VIDEO, PAYLOAD, "refused").rows()
OPEN_QUESTION = (
    "An identical call (toolu_1) was put to the person and has no answer yet; do not resubmit it. "
    "If it was declined, the end of the session that asked frees it, and `falkit orphans` can "
    "release it once 180 s have passed since it was asked."
)
ORPHANED_QUESTION = (
    "An identical call (toolu_1) was put to the person and no reply was recorded: it was "
    "declined or it is running. Ask which. If it was declined, `falkit orphans --release "
    "toolu_1 --reason TEXT` frees it, and so does the end of the session that asked; if it was "
    "approved, check the fal dashboard. Do not resubmit."
)


class Question(NamedTuple):
    """One way to be asked: the rows before it, the caps, the call, and what is then held."""

    rows: list[Event]
    total: float
    confirm: float
    call: ToolCall
    days: int
    rule: str
    held: float


NEW = video_call(tool_use_id="toolu_new")
DRAFT = video_call(tool_use_id="toolu_new", draft=True)
QUESTIONS = [
    pytest.param(Question([], 50, 100, DRAFT, 0, "price_unstated", 0.84), id="price not stated"),
    pytest.param(Question([], 50, 100, NEW, 100, "price_stale", 2.1), id="price too old"),
    pytest.param(Question([], 50, 2, NEW, 0, "confirm", 2.1), id="over the threshold"),
    pytest.param(Question([], 3, 100, NEW, 0, "confirm", 2.1), id="half of what remains"),
    pytest.param(Question(FINISHED, 50, 100, NEW, 0, "duplicate_finished", 2.1), id="a take"),
    pytest.param(Question(REFUSED, 50, 100, NEW, 0, "duplicate_error", 2.1), id="a refusal"),
    pytest.param(Question(BILLED_ORPHAN, 50, 100, NEW, 0, "duplicate_billed", 2.1), id="billed"),
]


def another(tool_use_id: str = "toolu_2") -> ToolCall:
    """A clip of another prompt, so it repeats nothing."""
    return video_call(tool_use_id=tool_use_id, prompt="another street")


def reservations(ledger: Ledger) -> list[Event]:
    return [row for row in rows_of(ledger.path) if row.kind == "reserved"]


@pytest.fixture
def orphans(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


@pytest.fixture
def confirming(put_rows: PutRows) -> None:
    """A budget under which every $2.10 clip is put to the person before it runs."""
    put_rows(budget_row(50.0, confirm_above_usd=2.0))


class TestEveryKindOfQuestion:
    @pytest.mark.parametrize("question", QUESTIONS)
    def test_the_worst_case_is_held_before_the_question_is_put(
        self, guard_on: GuardOn, ledger: Ledger, put_rows: PutRows, question: Question
    ) -> None:
        put_rows(budget_row(question.total, confirm_above_usd=question.confirm), *question.rows)
        guard = guard_on(TODAY + timedelta(days=question.days))

        verdict = guard.judge(question.call)

        [row] = [row for row in reservations(ledger) if row.text("tool_use_id") == "toolu_new"]
        assert (verdict.decision, verdict.rule) == ("ask", question.rule)
        assert (row.number("usd_reserved"), row.flag("asked")) == (question.held, True)
        assert f"up to {usd(question.held)}" in verdict.reason

    @pytest.mark.usefixtures("confirming")
    def test_the_hold_is_logged_with_the_endpoint_and_the_amount(
        self, guard: PreGuard, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            guard.judge(FIRST)

        messages = [record.getMessage() for record in caplog.records]
        assert f"{VIDEO}: $2.10 held until the person answers" in messages

    @pytest.mark.usefixtures("confirming")
    def test_the_hold_names_where_the_call_was_made_like_any_other_reservation(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(FIRST)

        [row] = reservations(ledger)
        assert (row.maybe_text("cwd"), row.maybe_text("session")) == (
            "/home/user/project",
            "sess-1",
        )
        assert (row.text("tool"), row.text("endpoint")) == ("submit_job", VIDEO)


class TestWhatIsNotHeld:
    def test_a_call_that_is_allowed_outright_is_not_marked_as_asked(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        guard.judge(FIRST)

        [row] = reservations(ledger)
        assert "asked" not in row.fields

    def test_a_call_that_a_cap_refuses_holds_nothing_whatever_else_it_would_ask(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.0, confirm_above_usd=1.0))

        verdict = guard.judge(FIRST)

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert reservations(ledger) == []

    @pytest.mark.usefixtures("confirming")
    def test_an_identical_call_refused_while_the_question_waits_holds_nothing_more(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(FIRST)

        guard.judge(video_call(tool_use_id="toolu_2"))

        assert [row.text("tool_use_id") for row in reservations(ledger)] == ["toolu_1"]

    def test_a_hold_that_cannot_be_written_never_ends_in_a_question(
        self,
        guard: PreGuard,
        put_rows: PutRows,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))

        def refuse(self: LedgerFile, data: bytes) -> None:
            raise LedgerStorageError("the disk is full")

        monkeypatch.setattr(LedgerFile, "append", refuse)

        verdict = guard.judge(FIRST)

        assert (verdict.decision, verdict.rule) == ("deny", "ledger_unavailable")
        assert "the disk is full" in verdict.reason


class TestTheHoldCounts:
    def test_against_the_total_cap(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(4.0, confirm_above_usd=2.0, t=NOON - 60))
        guard.judge(FIRST)

        verdict = guard.judge(another())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert denied_rules(ledger.path) == ["cap_total"]

    def test_against_the_cap_of_the_day(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0, daily_usd=4.0, confirm_above_usd=2.0, t=NOON - 60))
        guard.judge(FIRST)

        verdict = guard.judge(another())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_daily")

    def test_against_what_remains_for_the_next_question(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0, confirm_above_usd=100.0, t=NOON - 60))
        guard.judge(video_call(tool_use_id="toolu_1", draft=True))

        verdict = guard.judge(another())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert verdict.reason.endswith("more than half of the $4.16 that remains.")


@pytest.mark.usefixtures("confirming")
class TestAnIdenticalCallWhileTheQuestionIsOpen:
    def test_is_refused_as_a_call_in_flight_that_the_person_has_not_answered(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(FIRST)

        verdict = guard.judge(video_call(tool_use_id="toolu_2"))

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")
        assert verdict.reason == OPEN_QUESTION
        assert denied_rules(ledger.path) == ["duplicate_in_flight"]
        refusal = rows_of(ledger.path)[-1]
        assert refusal.number("usd_worst_case") == 2.1
        assert (refusal.text("endpoint"), refusal.text("input_sha256")) == (
            VIDEO,
            input_sha256(PAYLOAD),
        )

    @pytest.mark.parametrize(
        ("waited", "rule", "text"),
        [
            (179, "duplicate_in_flight", OPEN_QUESTION),
            (180, "duplicate_orphaned", ORPHANED_QUESTION),
            (3600, "duplicate_orphaned", ORPHANED_QUESTION),
        ],
    )
    def test_is_refused_as_an_orphan_once_no_answer_has_come_for_the_whole_wait(
        self, guard: PreGuard, clock: FakeClock, waited: float, rule: str, text: str
    ) -> None:
        guard.judge(FIRST)
        clock.now += waited

        verdict = guard.judge(video_call(tool_use_id="toolu_2"))

        assert (verdict.decision, verdict.rule) == ("deny", rule)
        assert verdict.reason == text

    def test_that_waits_without_an_answer_keeps_holding_its_worst_case_as_an_orphan(
        self, guard: PreGuard, ledger: Ledger, clock: FakeClock
    ) -> None:
        guard.judge(FIRST)
        clock.now += 600

        guard.judge(another())

        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, entry.usd_reserved, entry.asked) == ("orphaned", 2.1, True)

    def test_may_be_asked_again_once_the_person_released_the_question(
        self, guard: PreGuard, ledger: Ledger, clock: FakeClock, orphans: OrphansCommand
    ) -> None:
        guard.judge(FIRST)
        clock.now += 181
        run(orphans, "--release", "toolu_1", "--reason", "declined in the dialog")

        verdict = guard.judge(video_call(tool_use_id="toolu_2"))

        entries = ledger.snapshot().entries
        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert (entries["toolu_1"].state, entries["toolu_2"].state) == ("released", "reserved")

    def test_cannot_be_released_before_the_wait_is_over(
        self, ledger: Ledger, guard: PreGuard, clock: FakeClock, orphans: OrphansCommand
    ) -> None:
        guard.judge(FIRST)
        clock.now += 60

        result = run(orphans, "--release", "toolu_1", "--reason", "declined in the dialog")

        assert result.status != 0
        assert "toolu_1 is not an orphan: it is reserved" in result.err
        assert ledger.snapshot().entries["toolu_1"].state == "reserved"


@pytest.mark.usefixtures("confirming")
class TestTheSameCallJudgedAgain:
    def test_is_asked_again_and_held_once(self, guard: PreGuard, ledger: Ledger) -> None:
        first = guard.judge(FIRST)

        second = guard.judge(FIRST)

        assert (first.decision, second.decision, second.rule) == ("ask", "ask", "already_asked")
        assert second.reason == (
            f"submit_job on {VIDEO}: up to $2.10. This call was put to the person already and "
            "holds that amount until it is answered."
        )
        assert len(reservations(ledger)) == 1

    def test_keeps_its_reservation_without_a_new_question_once_a_hook_has_seen_it_run(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(
            *Call(
                "toolu_1", VIDEO, PAYLOAD, "pending", NOON - 30, reserved_usd=2.1, asked=True
            ).rows()
        )

        verdict = guard.judge(FIRST)

        assert (verdict.decision, verdict.rule) == ("allow", "already_reserved")

    def test_is_refused_when_the_same_id_comes_with_another_request(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(FIRST)

        verdict = guard.judge(another("toolu_1"))

        assert (verdict.decision, verdict.rule) == ("deny", "tool_use_reused")
        assert [row.flag("asked") for row in reservations(ledger)] == [True]
