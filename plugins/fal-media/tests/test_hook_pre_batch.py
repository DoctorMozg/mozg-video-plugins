"""The PreToolUse engine for submit_jobs: every request is priced and held as a call of its own."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fal_batch_docs import batch_call, batch_table, speech_item, video_item
from fal_hook_docs import SPEECH, TODAY, VIDEO, toy_models, video_call
from fal_ledger_docs import NOON, PutRows, budget_row, denied_rules, reserved, rows_of
from falkit.estimate import Estimator
from falkit.hook_pre import PreGuard
from falkit.journal_sent import Held
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.request_hash import input_sha256

# A confirmation threshold that no test batch reaches.
BIG = {"confirm_above_usd": 50.0}


class Sink:
    def __init__(self) -> None:
        self.held: list[Held] = []

    def record(self, held: Held) -> None:
        self.held.append(held)


@pytest.fixture
def sink() -> Sink:
    return Sink()


@pytest.fixture
def guard(ledger: Ledger, sink: Sink) -> PreGuard:
    return PreGuard(batch_table(), Estimator(toy_models(), today=lambda: TODAY), ledger, sent=sink)


@pytest.fixture
def budget(put_rows: PutRows) -> None:
    put_rows(budget_row(50.0, **BIG))


def held_rows(ledger: Ledger) -> list[Event]:
    return [row for row in rows_of(ledger.path) if row.kind == "reserved"]


@pytest.mark.usefixtures("budget")
class TestPricedAndHeld:
    def test_each_request_is_held_at_its_own_worst_case_under_its_own_key(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        call = batch_call([video_item(0), speech_item(1), video_item(2)])

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("allow", "reserved")
        rows = held_rows(ledger)
        assert [row.text("tool_use_id") for row in rows] == ["toolu_b:0", "toolu_b:1", "toolu_b:2"]
        assert [row.number("usd_reserved") for row in rows] == [2.1, 0.105, 2.1]
        assert {row.text("tool") for row in rows} == {"submit_job"}
        assert [row.text("endpoint") for row in rows] == [VIDEO, SPEECH, VIDEO]

    def test_the_hold_is_counted_in_the_spend_of_the_next_call(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(6.0, t=NOON - 60, **BIG))
        guard.judge(batch_call([video_item(0), video_item(1)]))

        verdict = guard.judge(video_call(tool_use_id="toolu_next", prompt="elsewhere"))

        assert verdict.rule == "cap_total"
        assert "$4.20 is already counted" in verdict.reason

    def test_the_hold_follows_the_order_of_the_list_not_the_index(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(batch_call([video_item(7), video_item(3)]))

        assert [row.text("tool_use_id") for row in held_rows(ledger)] == ["toolu_b:7", "toolu_b:3"]

    def test_a_submission_key_travels_in_the_key_of_its_hold(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        keyed = {**video_item(0), "submission_key": "take-1"}
        spaced = {**video_item(1), "submission_key": "not a clean key"}

        guard.judge(batch_call([keyed, spaced]))

        assert [row.text("tool_use_id") for row in held_rows(ledger)] == [
            "toolu_b:0:take-1",
            "toolu_b:1",
        ]

    def test_the_journal_hears_of_every_request_under_its_key(
        self, guard: PreGuard, sink: Sink
    ) -> None:
        guard.judge(batch_call([video_item(0), video_item(1)]))

        assert [(held.call_id, held.tool, held.asked) for held in sink.held] == [
            ("toolu_b:0", "submit_job", False),
            ("toolu_b:1", "submit_job", False),
        ]

    def test_a_single_submit_job_is_still_held_under_its_plain_call_id(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(video_call())

        assert verdict.rule == "reserved"
        [row] = held_rows(ledger)
        assert (row.text("tool_use_id"), row.text("tool")) == ("toolu_1", "submit_job")

    def test_the_largest_batch_of_eight_is_accepted(self, guard: PreGuard, ledger: Ledger) -> None:
        assert guard.judge(batch_call([speech_item(i) for i in range(8)])).rule == "reserved"
        assert len(held_rows(ledger)) == 8


class TestRefusals:
    def test_a_batch_over_the_cap_is_refused_whole_and_names_the_item_that_breaks_it(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0, **BIG))

        verdict = guard.judge(batch_call([video_item(4), video_item(5), video_item(6)]))

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert verdict.reason.startswith("Item 6: The total cap of $5.00 would be broken")
        assert "adds up to $6.30" in verdict.reason
        assert held_rows(ledger) == []
        assert denied_rules(ledger.path) == ["cap_total"]

    def test_the_daily_cap_counts_the_sum_too(self, guard: PreGuard, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0, daily_usd=3.0, **BIG))

        verdict = guard.judge(batch_call([video_item(0), video_item(1)]))

        assert verdict.rule == "cap_daily"
        assert verdict.reason.startswith("Item 1: The daily cap")

    def test_a_sum_that_fits_the_cap_exactly_is_asked_not_refused(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(4.2, **BIG))

        verdict = guard.judge(batch_call([video_item(0), video_item(1)]))

        # Past half of what remains it is asked, but the cap itself is not broken.
        assert (verdict.decision, verdict.rule) == ("ask", "confirm")

    @pytest.mark.usefixtures("budget")
    def test_an_unpriced_item_refuses_the_batch_and_holds_nothing(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        unknown = {"index": 2, "endpoint_id": "toy/unknown", "input": {"prompt": "x"}}

        verdict = guard.judge(batch_call([video_item(0), video_item(1), unknown]))

        assert (verdict.decision, verdict.rule) == ("deny", "unknown_endpoint")
        assert verdict.reason.startswith("Item 2: No price rule exists for toy/unknown")
        assert held_rows(ledger) == []

    @pytest.mark.usefixtures("budget")
    def test_an_input_that_cannot_be_priced_refuses_the_batch(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        verdict = guard.judge(batch_call([video_item(0), video_item(1, resolution="4k")]))

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert verdict.reason.startswith("Item 1: ")
        assert held_rows(ledger) == []

    @pytest.mark.usefixtures("budget")
    def test_an_unresolved_plan_form_in_one_item_refuses_the_batch(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        form = video_item(1, image_url="@file:plates/hero.png")

        verdict = guard.judge(batch_call([video_item(0), form]))

        assert (verdict.decision, verdict.rule) == ("deny", "unresolved_form")
        assert verdict.reason.startswith("Item 1: ")
        assert held_rows(ledger) == []

    @pytest.mark.usefixtures("budget")
    def test_two_identical_requests_in_one_batch_are_refused(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        twin = {**video_item(0), "index": 5}

        verdict = guard.judge(batch_call([video_item(0), twin]))

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_batch")
        assert "items 0 and 5" in verdict.reason
        assert held_rows(ledger) == []

    @pytest.mark.usefixtures("budget")
    def test_a_request_that_repeats_a_job_in_flight_refuses_the_batch(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(video_call(tool_use_id="toolu_old", prompt="a quiet street 1"))

        verdict = guard.judge(batch_call([video_item(0), video_item(1)]))

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")
        assert verdict.reason.startswith("Item 1: ")
        assert [row.text("tool_use_id") for row in held_rows(ledger)] == ["toolu_old"]

    def test_without_a_budget_nothing_is_held(self, guard: PreGuard, ledger: Ledger) -> None:
        verdict = guard.judge(batch_call([video_item(0)]))

        assert (verdict.decision, verdict.rule) == ("deny", "no_budget")
        assert held_rows(ledger) == []

    @pytest.mark.usefixtures("budget")
    def test_a_damaged_ledger_stops_the_batch(self, guard: PreGuard, ledger: Ledger) -> None:
        with ledger.path.open("ab") as handle:
            handle.write(b"garbage\n")

        assert guard.judge(batch_call([video_item(0)])).rule == "ledger_damaged"

    @pytest.mark.usefixtures("budget")
    @pytest.mark.parametrize(
        "requests",
        [
            [],
            [video_item(i) for i in range(9)],
            [video_item(0), video_item(0, prompt="other")],
            [{"endpoint_id": VIDEO, "input": {"duration": 4}}],
            [{**video_item(0), "index": True}],
            [{**video_item(0), "index": "0"}],
            [{**video_item(0), "index": 1.0}],
            ["not an object"],
            [{"index": 0, "input": {"duration": 4}}],
            [{"index": 0, "endpoint_id": VIDEO}],
            "not a list",
            None,
        ],
        ids=range(12),
    )
    def test_a_request_list_that_cannot_be_read_is_refused_before_any_hold(
        self, guard: PreGuard, ledger: Ledger, requests: object
    ) -> None:
        verdict = guard.judge(batch_call(requests))

        assert (verdict.decision, verdict.rule) == ("deny", "bad_input")
        assert held_rows(ledger) == []


class TestQuestions:
    def test_a_sum_at_the_confirmation_threshold_is_asked_with_every_item_held(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, sink: Sink
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=6.0))

        verdict = guard.judge(batch_call([video_item(0), video_item(1), video_item(2)]))

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert "submit_jobs with 3 request(s): up to $6.30" in verdict.reason
        assert [row.flag("asked") for row in held_rows(ledger)] == [True, True, True]
        assert [held.asked for held in sink.held] == [True, True, True]

    @pytest.mark.usefixtures("budget")
    def test_a_stale_price_of_one_item_is_asked_under_its_index(self, ledger: Ledger) -> None:
        late = TODAY + timedelta(days=400)
        guard = PreGuard(batch_table(), Estimator(toy_models(), today=lambda: late), ledger)

        verdict = guard.judge(batch_call([video_item(0), video_item(1)]))

        assert (verdict.decision, verdict.rule) == ("ask", "price_stale")
        assert "Item 0: " in verdict.reason
        assert len(held_rows(ledger)) == 2

    @pytest.mark.parametrize("mode", ["auto", "bypassPermissions"])
    def test_where_nobody_would_see_the_question_the_batch_is_refused_unheld(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows, mode: str
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))

        verdict = guard.judge(batch_call([video_item(0), video_item(1)], mode=mode))

        assert (verdict.decision, verdict.rule) == ("deny", "batch_ask_unheard")
        assert "submit_job" in verdict.reason
        assert held_rows(ledger) == []

    def test_asking_again_for_the_same_call_does_not_become_a_yes(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))
        call = batch_call([video_item(0), video_item(1)])
        guard.judge(call)

        again = guard.judge(call)

        assert (again.decision, again.rule) == ("ask", "already_asked")
        assert len(held_rows(ledger)) == 2


@pytest.mark.usefixtures("budget")
class TestSameCallAgain:
    def test_a_held_batch_keeps_its_reservation_and_adds_none(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        call = batch_call([video_item(0), video_item(1)])
        guard.judge(call)

        again = guard.judge(call)

        assert (again.decision, again.rule) == ("allow", "already_reserved")
        assert len(held_rows(ledger)) == 2

    def test_the_call_id_cannot_be_reused_for_other_requests(
        self, guard: PreGuard, ledger: Ledger
    ) -> None:
        guard.judge(batch_call([video_item(0), video_item(1)]))

        other = guard.judge(batch_call([video_item(0), video_item(1, prompt="changed")]))

        assert (other.decision, other.rule) == ("deny", "tool_use_reused")
        assert len(held_rows(ledger)) == 2

    def test_a_partly_held_batch_is_not_waved_through(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        sha = input_sha256(video_item(0)["input"])  # type: ignore[arg-type]
        put_rows(
            reserved("toolu_b:0", NOON - 60, endpoint=VIDEO, input_sha256=sha, usd_reserved=2.1)
        )

        verdict = guard.judge(batch_call([video_item(0), video_item(1)]))

        assert (verdict.decision, verdict.rule) == ("deny", "batch_partly_held")
