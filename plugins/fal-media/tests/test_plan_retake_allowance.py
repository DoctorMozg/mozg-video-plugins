"""`plan next --step` counts the user's retakes against the retake allowance of the budget."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, FakeClock, PutRows, budget_row, event, state_of
from fal_plan_cli_docs import PLATE_DONE, SHOT_DONE, document_of, run
from fal_plan_cli_docs import chain_plan as chain_plan  # the fixtures
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    MakeFile,
    clip_from,
    plan,
    plan_of,
    plate,
    rows_of,
    shot_payload,
    status_for,
    write_plan,
)
from falkit.budget_report import RetakeCheck
from falkit.command import EXIT_OK
from falkit.journal_calls import JournalCall, join
from falkit.journal_rows import Head
from falkit.journal_store import Journal
from falkit.ledger_entry import Allowance
from falkit.ledger_events import Event
from falkit.ledger_money import Totals
from falkit.plan_cli import PlanCommand
from falkit.plan_next import retakes_since

WORDS = "Retake up to two shots, no more than $9, through Sunday"
DAY = "2026-10-24"
ALLOWANCE = Allowance(9.0, 2, DAY, WORDS)
SET_AT = NOON - 3600
CHAIN = plan_of(plate(), clip_from("plate"))
KEY_CHAIN = plan_of(plate(), clip_from("plate", key="opening"))
ONE_USED = (
    f"allowance: this retake is inside it (1 of 2 tries and $1.00 of $9.00 used, until {DAY})"
)


def allowed_budget(tries: int = 2, usd: float = 9.0, until: str = DAY) -> Event:
    """A $50.00 budget recorded an hour before the test clock, with the user's allowance on it."""
    fields = {"allow_usd": usd, "allow_tries": tries, "allow_until": until, "allow_reason": WORDS}
    return event("budget", SET_AT, total_usd=50.0, **fields)


def shot(call: str, take: int, at: float, charged: float = 1.0) -> Call:
    return Call(call, FROM_IMAGES, shot_payload(LINK, take), started=at, charged_usd=charged)


@dataclass(frozen=True)
class Sent:
    """A sent row of the journal for a call of another plan."""

    call: str
    at: float
    plan_id: str | None = "older"
    step_id: str | None = "shot"


JournalCalls = Callable[..., tuple[JournalCall, ...]]


@pytest.fixture
def journal_calls(journal: Journal, clock: FakeClock) -> JournalCalls:
    def write(*rows: Sent) -> tuple[JournalCall, ...]:
        for row in rows:
            clock.now = row.at
            head = Head(row.call, FROM_IMAGES, plan_id=row.plan_id, step_id=row.step_id)
            journal.add(
                "sent", head, {"tool": "submit_job", "input": PIER, "input_sha256": "0" * 64}
            )
        clock.now = NOON
        return join(journal.read().rows)

    return write


class TestWhichCallsAreRetakes:
    def test_the_first_call_of_a_request_is_no_retake_and_each_later_one_is(self) -> None:
        status = status_for(CHAIN, PLATE_DONE, shot("s1", 1, NOON - 60), shot("s2", 2, NOON - 30))

        assert retakes_since(status, (), SET_AT) == {"s2"}

    def test_a_key_requests_candidates_are_no_retakes_and_a_call_past_them_is(self) -> None:
        calls = (shot("s1", 1, NOON - 90), shot("s2", 2, NOON - 60), shot("s3", 3, NOON - 30))
        status = replace(status_for(KEY_CHAIN, PLATE_DONE, *calls), candidates=2)

        assert retakes_since(status, (), SET_AT) == {"s3"}

    def test_three_candidates_are_three_calls_without_a_retake(self) -> None:
        calls = (shot("s1", 1, NOON - 90), shot("s2", 2, NOON - 60), shot("s3", 3, NOON - 30))
        status = replace(status_for(KEY_CHAIN, PLATE_DONE, *calls), candidates=3)

        assert retakes_since(status, (), SET_AT) == frozenset()

    def test_a_request_with_no_key_still_retakes_from_its_second_call(self) -> None:
        calls = (shot("s1", 1, NOON - 60), shot("s2", 2, NOON - 30))
        status = replace(status_for(CHAIN, PLATE_DONE, *calls), candidates=3)

        assert retakes_since(status, (), SET_AT) == {"s2"}

    def test_journal_calls_of_a_key_request_count_toward_its_candidates(
        self, journal_calls: JournalCalls
    ) -> None:
        calls = journal_calls(Sent("j1", NOON - 50, plan_id="demo"))
        status = replace(status_for(KEY_CHAIN, PLATE_DONE, shot("s1", 1, NOON - 60)), candidates=2)

        assert retakes_since(status, calls, SET_AT) == frozenset()
        assert retakes_since(replace(status, candidates=1), calls, SET_AT) == {"j1"}

    def test_requests_are_not_mixed(self) -> None:
        status = status_for(CHAIN, Call("p1", PLATE, PIER, started=NOON - 90), shot("s1", 1, NOON))

        assert retakes_since(status, (), SET_AT) == frozenset()

    def test_a_retake_before_the_allowance_does_not_count_but_a_later_one_does(self) -> None:
        calls = (shot("s1", 1, 100.0), shot("s2", 2, SET_AT - 1), shot("s3", 3, SET_AT))

        assert retakes_since(status_for(CHAIN, PLATE_DONE, *calls), (), SET_AT) == {"s3"}

    def test_calls_of_other_plans_count_by_their_plan_and_step_in_the_journal(
        self, journal_calls: JournalCalls
    ) -> None:
        calls = journal_calls(
            Sent("o1", SET_AT - 10),
            Sent("o2", NOON - 50),
            Sent("x1", NOON - 40, step_id="plate"),
        )

        assert retakes_since(status_for(CHAIN), calls, SET_AT) == {"o2"}

    @pytest.mark.parametrize("unknown", [{"step_id": None}, {"plan_id": None}])
    def test_journal_calls_that_name_no_request_are_no_retakes(
        self, journal_calls: JournalCalls, unknown: dict[str, None]
    ) -> None:
        calls = journal_calls(Sent("n1", NOON - 30, **unknown), Sent("n2", NOON - 20, **unknown))

        assert retakes_since(status_for(CHAIN), calls, SET_AT) == frozenset()

    def test_a_call_both_records_know_is_counted_once_at_its_ledger_time(
        self, journal_calls: JournalCalls
    ) -> None:
        calls = journal_calls(Sent("s1", NOON - 10, plan_id="demo"))
        status = status_for(CHAIN, PLATE_DONE, shot("s1", 1, NOON - 60), shot("s2", 2, NOON - 30))

        assert retakes_since(status, calls, SET_AT) == {"s2"}

    def test_the_first_call_is_the_earliest_whichever_record_told_of_it_first(
        self, journal_calls: JournalCalls
    ) -> None:
        calls = journal_calls(Sent("j1", NOON - 10, plan_id="demo"))
        status = status_for(CHAIN, PLATE_DONE, shot("s1", 1, NOON - 60))

        assert retakes_since(status, calls, SET_AT) == {"j1"}


def check_of(*events: Event, retakes: tuple[str, ...] = (), worst: float = 1.0) -> RetakeCheck:
    return RetakeCheck.of(state_of(*events), DAY, retakes, worst)


class TestTheCheck:
    def test_without_an_allowance_every_retake_needs_the_user(self) -> None:
        check = check_of(budget_row(50.0))

        assert check.why_not == "no allowance is recorded"
        assert check.text() == "allowance: none is recorded, so this retake needs the user's yes"
        assert check.document()["allowance"] is None

    def test_a_retake_inside_it_says_what_is_used(self) -> None:
        check = check_of(allowed_budget(), *rows_of(shot("s2", 2, NOON)), retakes=("s2",))

        assert check.why_not is None
        assert check.text() == ONE_USED

    def test_its_money_counts_only_the_retakes_the_ledger_holds(self) -> None:
        rows = rows_of(shot("s1", 1, NOON, charged=4.0), shot("s2", 2, NOON, charged=2.5))

        check = check_of(allowed_budget(), *rows, retakes=("s2", "gone"))

        assert (check.tries, check.spent) == (2, Totals(charged_usd=2.5))

    @pytest.mark.parametrize(
        ("until", "inside"), [(DAY, True), ("2026-10-23", False), ("2026-10-25", True)]
    )
    def test_it_holds_through_its_last_day(self, until: str, inside: bool) -> None:
        check = check_of(allowed_budget(until=until))

        assert (check.why_not is None) is inside
        if not inside:
            assert check.why_not == f"it ended on {until}"

    @pytest.mark.parametrize(("tries", "inside"), [(1, False), (2, True)])
    def test_the_last_try_is_inside_and_none_after_it(self, tries: int, inside: bool) -> None:
        check = check_of(
            allowed_budget(tries=tries), *rows_of(shot("s2", 2, NOON)), retakes=("s2",)
        )

        assert (check.why_not is None) is inside
        if not inside:
            assert check.why_not == f"its {tries} tries are used"

    @pytest.mark.parametrize(("worst", "inside"), [(8.0, True), (8.01, False)])
    def test_the_worst_case_must_fit_what_is_left(self, worst: float, inside: bool) -> None:
        events = (allowed_budget(), *rows_of(shot("s2", 2, NOON)))

        check = check_of(*events, retakes=("s2",), worst=worst)

        assert (check.why_not is None) is inside
        if not inside:
            assert check.why_not == "$8.00 of it is left, and this take may cost up to $8.01"

    def test_an_outside_retake_says_why_and_that_it_needs_the_user(self) -> None:
        check = check_of(allowed_budget(until="2026-10-23"))

        assert check.text() == (
            "allowance: this retake is outside it, as it ended on 2026-10-23 (0 of 2 tries and "
            "$0.00 of $9.00 used, until 2026-10-23); it needs the user's yes"
        )

    def test_the_document_carries_the_allowance_and_its_use(self) -> None:
        check = check_of(allowed_budget(), *rows_of(shot("s2", 2, NOON)), retakes=("s2",))

        assert check.document() == {
            "allowance": {"usd": 9.0, "tries": 2, "until": DAY, "reason": WORDS},
            "tries_used": 1,
            "usd_used": 1.0,
            "inside": True,
            "why_not": None,
        }

    def test_a_negative_worst_case_is_refused(self) -> None:
        with pytest.raises(ValueError, match="worst_usd"):
            check_of(budget_row(50.0), worst=-0.01)


class TestPlanNext:
    def test_a_retake_shows_the_allowance_before_its_input(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        calls = (PLATE_DONE, SHOT_DONE, shot("s2", 2, SET_AT - 60), shot("s3", 3, NOON - 60))
        put_rows(allowed_budget(), *rows_of(*calls))

        lines = run(command, "next", str(chain_plan), "--step", "shot").out.splitlines()

        assert lines[0] == "next: shot (video, take 4)"
        assert lines[lines.index("input:") - 1] == ONE_USED

    def test_retakes_of_earlier_plans_take_from_it_too(
        self,
        command: PlanCommand,
        chain_plan: Path,
        put_rows: PutRows,
        journal_calls: JournalCalls,
    ) -> None:
        journal_calls(Sent("o1", NOON - 300), Sent("o2", NOON - 200))
        put_rows(allowed_budget(tries=1), *rows_of(PLATE_DONE, SHOT_DONE))

        result = run(command, "next", str(chain_plan), "--step", "shot")

        assert "allowance: this retake is outside it, as its 1 tries are used" in result.out

    def test_without_an_allowance_the_retake_needs_the_user(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *rows_of(PLATE_DONE, SHOT_DONE))

        document = document_of(run(command, "next", str(chain_plan), "--step", "shot", "--json"))

        retake = document["retake"]
        assert isinstance(retake, dict)
        assert (retake["allowance"], retake["inside"]) == (None, False)

    def test_the_first_take_of_a_request_is_no_retake(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE))

        result = run(command, "next", str(chain_plan), "--step", "shot")
        document = document_of(run(command, "next", str(chain_plan), "--step", "shot", "--json"))

        assert result.status == EXIT_OK
        assert "allowance:" not in result.out
        assert document["retake"] is None

    def test_the_next_ready_request_is_no_retake_either(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE))

        document = document_of(run(command, "next", str(chain_plan), "--json"))

        assert document["retake"] is None


@pytest.fixture
def keyed_chain(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(plate(), clip_from("plate", key="opening")))


class TestCandidatesInPlanNext:
    def test_the_second_candidate_is_offered_with_no_allowance(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE, SHOT_DONE))

        result = run(command, "next", str(keyed_chain))
        document = document_of(run(command, "next", str(keyed_chain), "--json"))

        assert result.out.splitlines()[0] == "next: shot (video, take 2)"
        assert "allowance:" not in result.out
        assert document["retake"] is None

    def test_asked_for_by_name_the_second_candidate_is_no_retake_either(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE, SHOT_DONE))

        document = document_of(run(command, "next", str(keyed_chain), "--step", "shot", "--json"))

        assert document["retake"] is None

    def test_a_third_call_past_two_candidates_is_a_retake(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE, SHOT_DONE, shot("s2", 2, NOON - 30)))

        done = run(command, "next", str(keyed_chain))
        again = run(command, "next", str(keyed_chain), "--step", "shot")

        assert done.out == "every request is verified (2 request(s))\n"
        assert again.out.splitlines()[0] == "next: shot (video, take 3)"
        inside = "allowance: this retake is inside it (0 of 2 tries and $0.00 of $9.00 used"
        assert f"{inside}, until {DAY})" in again.out

    def test_a_retake_of_a_candidate_counts_against_the_allowance(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        made = (PLATE_DONE, SHOT_DONE, shot("s2", 2, NOON - 30), shot("s3", 3, NOON - 20))
        put_rows(allowed_budget(), *rows_of(*made))

        again = run(command, "next", str(keyed_chain), "--step", "shot")

        assert "allowance: this retake is inside it (1 of 2 tries and $1.00 of $9.00" in again.out

    def test_one_take_set_by_the_user_makes_the_request_done_after_its_first(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE, SHOT_DONE))
        run(command, "candidates", str(keyed_chain), "--n", "1")

        result = run(command, "next", str(keyed_chain))
        again = run(command, "next", str(keyed_chain), "--step", "shot")

        assert result.out == "every request is verified (2 request(s))\n"
        assert "allowance: this retake is inside it (0 of 2 tries" in again.out

    def test_a_changed_plan_file_gets_the_default_again(
        self, command: PlanCommand, keyed_chain: Path, put_rows: PutRows
    ) -> None:
        put_rows(allowed_budget(), *rows_of(PLATE_DONE, SHOT_DONE))
        run(command, "candidates", str(keyed_chain), "--n", "1")
        keyed_chain.write_text(keyed_chain.read_text() + "\n")

        result = run(command, "next", str(keyed_chain))

        assert result.out.splitlines()[0] == "next: shot (video, take 2)"
