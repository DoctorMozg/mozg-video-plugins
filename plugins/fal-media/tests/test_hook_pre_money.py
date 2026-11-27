"""The PreToolUse engine: duplicates, caps, questions to the person, and what is left to spend."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fal_hook_docs import SPEECH, TODAY, VIDEO, GuardOn, input_of, tool_call, toy_models, video_call
from fal_ledger_docs import (
    NOON,
    PutRows,
    budget_row,
    denied_rules,
    event,
    failed_call,
    reserved,
    rows_of,
    utc_day,
)
from falkit.estimate import Estimator
from falkit.estimate_core import KnownLengths
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard, Verdict
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.models import Models
from falkit.request_hash import input_sha256
from falkit.tools import ToolTable

DAY = 86_400.0
# Younger than the 180 s a reservation may wait for its reply, so it is still in flight.
STARTED = NOON - 120
SAME_SHA = input_sha256(input_of(video_call()))
OTHER_SHA = input_sha256({"prompt": "something else"})


def sha_of(call: ToolCall) -> str:
    return input_sha256(input_of(call))


def over_a_cap(verdict: Verdict) -> bool:
    return verdict.rule.startswith("cap_")


def earlier(tool_use_id: str = "toolu_old", **fields: object) -> Event:
    """A reservation for the very request that the tests then ask for again."""
    base: dict[str, object] = {"endpoint": VIDEO, "input_sha256": SAME_SHA, "usd_reserved": 2.1}
    return reserved(tool_use_id, STARTED, **{**base, **fields})


def after(tool_use_id: str, kind: str, seconds: int, **fields: object) -> Event:
    """A row that follows the reservation of the call by some seconds."""
    return event(kind, STARTED + seconds, tool_use_id=tool_use_id, **fields)


def spent(tool_use_id: str, usd: float, t: float = STARTED) -> list[Event]:
    """A call of another request that finished and was measured at this charge."""
    return [
        reserved(tool_use_id, t, input_sha256=OTHER_SHA, usd_reserved=2.1),
        event("completed", t + 1, tool_use_id=tool_use_id),
        event("fetched", t + 2, tool_use_id=tool_use_id),
        event("verified", t + 3, tool_use_id=tool_use_id, usd_charged=usd),
    ]


def finished(tool_use_id: str = "toolu_old", **fields: object) -> list[Event]:
    return [
        earlier(tool_use_id, **fields),
        after(tool_use_id, "completed", 10),
        after(tool_use_id, "fetched", 20),
    ]


class TestTotalCap:
    @pytest.mark.parametrize(
        ("total", "over"), [(2.1, False), (2.11, False), (2.09, True), (0.01, True)]
    )
    def test_a_call_breaks_the_cap_only_when_it_passes_it(
        self, guard: PreGuard, put_rows: PutRows, total: float, over: bool
    ) -> None:
        put_rows(budget_row(total))

        assert over_a_cap(guard.judge(video_call())) is over

    def test_the_refusal_gives_the_cap_the_money_counted_and_the_cost(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.09))

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert verdict.reason == (
            "The total cap of $2.09 would be broken: $0.00 is already counted ($0.00 held at "
            "worst case, $0.00 charged) and this call adds up to $2.10. Ask the user to raise "
            "the cap with `falkit budget set`, or to settle old reservations."
        )
        [row] = [row for row in rows_of(ledger.path) if row.kind == "denied"]
        assert (row.text("rule"), row.number("usd_worst_case")) == ("cap_total", 2.1)

    def test_a_call_in_flight_counts_at_its_worst_case(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), earlier(input_sha256=OTHER_SHA, usd_reserved=3.0))

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert verdict.rule == "cap_total"
        assert "$3.00 is already counted ($3.00 held at worst case, $0.00 charged)" in (
            verdict.reason
        )

    def test_a_measured_call_counts_at_what_it_cost(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0), *spent("toolu_old", 1.0))

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert verdict.rule == "cap_total"
        assert "$1.00 is already counted ($0.00 held at worst case, $1.00 charged)" in (
            verdict.reason
        )

    def test_a_measured_call_leaves_room_for_the_rest(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.1), *spent("toolu_old", 1.0))

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_a_call_that_failed_before_it_started_costs_nothing(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        free = failed_call("toolu_old", STARTED, kind="validation")
        put_rows(budget_row(2.1), *free)

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_the_person_settling_a_call_replaces_the_estimate(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        settled = after("toolu_old", "settled", 30, usd=0.5)
        put_rows(budget_row(2.7), earlier(input_sha256=OTHER_SHA), settled)

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_floating_point_noise_does_not_break_a_cap(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.3), *spent("toolu_old", 1.2))

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_calls_before_the_start_day_of_the_budget_do_not_count(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        old_spend = spent("toolu_old", 2.5, t=NOON - 2 * DAY)
        put_rows(budget_row(3.0, since=utc_day(NOON)), *old_spend)

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_without_a_start_day_every_earlier_call_counts(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0), *spent("toolu_old", 2.5, t=NOON - 2 * DAY))

        assert guard.judge(video_call(tool_use_id="toolu_new")).rule == "cap_total"


class TestDailyCap:
    def test_a_call_that_breaks_the_daily_cap_is_refused_and_named_so(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, daily_usd=3.0), *spent("toolu_old", 1.0))

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("deny", "cap_daily")
        assert verdict.reason.startswith("The daily cap of $3.00 would be broken: $1.00 is already")

    @pytest.mark.parametrize(
        ("daily", "over"), [(3.1, False), (3.09, True), (2.1, True), (2.11, True)]
    )
    def test_the_daily_cap_is_judged_at_its_boundary(
        self, guard: PreGuard, put_rows: PutRows, daily: float, over: bool
    ) -> None:
        put_rows(budget_row(50.0, daily_usd=daily), *spent("toolu_old", 1.0))

        assert over_a_cap(guard.judge(video_call(tool_use_id="toolu_new"))) is over

    def test_yesterday_counts_against_the_total_but_not_the_daily_cap(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0, daily_usd=3.0), *spent("toolu_old", 2.5, t=NOON - DAY))

        assert not over_a_cap(guard.judge(video_call(tool_use_id="toolu_new")))

    def test_yesterday_still_counts_against_the_total(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(4.5, daily_usd=3.0), *spent("toolu_old", 2.5, t=NOON - DAY))

        assert guard.judge(video_call(tool_use_id="toolu_new")).rule == "cap_total"

    def test_the_total_cap_is_named_first_when_both_are_broken(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(1.0, daily_usd=1.0))

        assert guard.judge(video_call()).rule == "cap_total"

    @pytest.mark.parametrize(
        ("total", "daily"), [(50.0, 4.2), (4.2, 50.0)], ids=["daily is smaller", "total is smaller"]
    )
    def test_the_budget_that_remains_is_the_smaller_of_the_two_caps(
        self, guard: PreGuard, put_rows: PutRows, total: float, daily: float
    ) -> None:
        put_rows(budget_row(total, daily_usd=daily))

        verdict = guard.judge(video_call())

        assert verdict.reason == f"Reserved up to $2.10 for {VIDEO}; $2.10 of the budget remains."


class TestDuplicates:
    def test_a_call_that_holds_a_reservation_blocks_the_same_request(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), earlier())

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_in_flight")
        assert verdict.reason == (
            "An identical call is already in flight as toolu_old, with no request id yet. "
            "Poll it with wait_for_jobs; do not resubmit. Once its result is recorded, an "
            "identical retake asks for confirmation as duplicate_finished."
        )
        assert denied_rules(ledger.path) == ["duplicate_in_flight"]

    def test_a_submitted_call_is_named_by_its_request_id(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        pending = after("toolu_old", "pending", 10, request_id="req-77")
        put_rows(budget_row(), earlier(), pending)

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert "already in flight as req-77." in verdict.reason

    def test_an_orphan_blocks_the_same_request_and_says_where_to_look(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        orphan = after("toolu_old", "orphaned", 60, reason="no reply")
        put_rows(budget_row(), earlier(), orphan)

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("deny", "duplicate_orphaned")
        assert "recorded as orphaned" in verdict.reason
        assert "falkit orphans" in verdict.reason
        assert "do not resubmit" in verdict.reason
        assert denied_rules(ledger.path) == ["duplicate_orphaned"]

    def test_a_reservation_nobody_answered_becomes_an_orphan_and_blocks_alike(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        silent = reserved("toolu_old", NOON - 181, endpoint=VIDEO, input_sha256=SAME_SHA)
        put_rows(budget_row(), silent)

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert verdict.rule == "duplicate_orphaned"

    def test_the_duplicate_refusal_carries_the_cost_that_was_avoided(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), earlier())

        guard.judge(video_call(tool_use_id="toolu_new"))

        [row] = [row for row in rows_of(ledger.path) if row.kind == "denied"]
        assert row.number("usd_worst_case") == 2.1

    def test_two_calls_in_a_row_with_one_request_get_one_reservation(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        first = guard.judge(video_call(tool_use_id="toolu_1"))
        second = guard.judge(video_call(tool_use_id="toolu_2"))

        assert (first.rule, second.rule) == ("reserved", "duplicate_in_flight")
        assert "already in flight as toolu_1" in second.reason
        assert list(ledger.snapshot().entries) == ["toolu_1"]

    def test_a_finished_take_is_asked_about_not_refused(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *finished())

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_finished")
        assert verdict.reason == (
            f"submit_job on {VIDEO}: up to $2.10 (expected $2.00). An identical input already "
            "produced a result (call toolu_old, fetched); another take costs up to $2.10."
        )
        assert list(ledger.snapshot().entries) == ["toolu_old", "toolu_new"]

    def test_a_refusal_by_the_vendor_is_asked_about_because_it_may_have_been_billed(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        refusal = {"phase": "result", "error": {"kind": "content_policy"}}
        put_rows(budget_row(), earlier(), after("toolu_old", "refused", 10, **refusal))

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_error")
        assert verdict.reason == (
            f"submit_job on {VIDEO}: up to $2.10 (expected $2.00). An identical call ended in "
            "content_policy (call toolu_old, refused) and may have been billed; running it "
            "again costs up to $2.10."
        )

    @pytest.mark.parametrize("kind", ["timeout", "unclassified"])
    def test_a_submit_that_may_have_been_accepted_is_asked_about(
        self, guard: PreGuard, put_rows: PutRows, kind: str
    ) -> None:
        failure = after("toolu_old", "failed", 10, phase="call", error={"kind": kind})
        put_rows(budget_row(), earlier(), failure)

        verdict = guard.judge(video_call(tool_use_id="toolu_new"))

        assert (verdict.decision, verdict.rule) == ("ask", "duplicate_error")
        assert f"ended in {kind} (call toolu_old, failed)" in verdict.reason

    def test_a_call_that_failed_before_it_started_may_be_repeated_freely(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        rejected = after("toolu_old", "failed", 10, phase="call", error={"kind": "validation"})
        put_rows(budget_row(), earlier(), rejected)

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    @pytest.mark.parametrize("closing", ["cancelled", "released"])
    def test_a_call_the_person_closed_may_be_repeated_freely(
        self, guard: PreGuard, put_rows: PutRows, closing: str
    ) -> None:
        put_rows(budget_row(), earlier(), after("toolu_old", closing, 10))

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    def test_the_same_input_on_another_endpoint_is_another_request(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), earlier(endpoint=SPEECH))

        assert guard.judge(video_call(tool_use_id="toolu_new")).decision == "allow"

    def test_another_input_on_the_same_endpoint_is_another_request(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), earlier())

        verdict = guard.judge(video_call(tool_use_id="toolu_new", prompt="a different street"))

        assert verdict.decision == "allow"

    def test_a_take_in_flight_is_refused_even_when_an_earlier_one_finished(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(), *finished("toolu_done"), earlier("toolu_running"))

        assert guard.judge(video_call(tool_use_id="toolu_new")).rule == "duplicate_in_flight"

    def test_a_finished_duplicate_is_still_refused_when_it_breaks_a_cap(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0), *finished())

        assert guard.judge(video_call(tool_use_id="toolu_new")).rule == "cap_total"


class TestQuestions:
    @pytest.mark.parametrize(
        ("limit", "decision"), [(2.0, "ask"), (2.1, "ask"), (2.11, "allow"), (5.0, "allow")]
    )
    def test_a_call_costing_the_set_amount_or_more_asks_first(
        self, guard: PreGuard, put_rows: PutRows, limit: float, decision: str
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=limit))

        assert guard.judge(video_call()).decision == decision

    def test_the_question_names_the_threshold_the_cost_and_the_expected_price(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert verdict.reason == (
            f"submit_job on {VIDEO}: up to $2.10 (expected $2.00). This call costs up to $2.10, "
            "at or above the confirmation threshold of $2.00."
        )

    def test_a_call_that_is_over_half_of_what_remains_asks(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(3.0))

        verdict = guard.judge(video_call())

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")
        assert verdict.reason.endswith("more than half of the $3.00 that remains.")

    @pytest.mark.parametrize(
        ("total", "decision"), [(4.2, "allow"), (4.19, "ask"), (4.21, "allow")]
    )
    def test_half_of_what_remains_is_judged_at_its_boundary(
        self, guard: PreGuard, put_rows: PutRows, total: float, decision: str
    ) -> None:
        put_rows(budget_row(total))

        assert guard.judge(video_call()).decision == decision

    def test_a_question_holds_the_worst_case_until_it_is_answered(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))

        guard.judge(video_call())

        [_, held] = rows_of(ledger.path)
        assert (held.kind, held.text("tool_use_id"), held.number("usd_reserved")) == (
            "reserved",
            "toolu_1",
            2.1,
        )
        assert held.flag("asked") is True

    def test_the_same_call_is_asked_again_every_time(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=2.0))

        verdicts = [guard.judge(video_call()) for _ in range(2)]

        assert [verdict.decision for verdict in verdicts] == ["ask", "ask"]

    def test_several_reasons_to_ask_come_in_one_question(
        self, guard_on: GuardOn, put_rows: PutRows
    ) -> None:
        call = video_call(tool_use_id="toolu_new", draft=True)
        put_rows(budget_row(50.0, confirm_above_usd=0.5), *finished(input_sha256=sha_of(call)))

        verdict = guard_on(TODAY + timedelta(days=91)).judge(call)

        assert (verdict.decision, verdict.rule) == ("ask", "price_unstated")
        assert "draft preview: the vendor states no price for it" in verdict.reason
        assert "price row(s) behind this estimate are over 90 days old" in verdict.reason
        assert "An identical input already produced a result" in verdict.reason
        assert "at or above the confirmation threshold of $0.50" in verdict.reason

    def test_a_hard_refusal_wins_over_every_question(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        call = video_call(tool_use_id="toolu_new", draft=True)
        put_rows(budget_row(0.5, confirm_above_usd=0.1), *finished(input_sha256=sha_of(call)))

        verdict = guard.judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
        assert denied_rules(ledger.path) == ["cap_total"]


class TestPriceQuestions:
    def test_an_input_the_vendor_states_no_price_for_is_asked_about_at_the_known_rate(
        self, guard: PreGuard, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard.judge(video_call(draft=True))

        assert (verdict.decision, verdict.rule) == ("ask", "price_unstated")
        assert verdict.reason.startswith(f"submit_job on {VIDEO}: up to $0.84 (expected $0.80). ")
        assert "counted at the 480p rate" in verdict.reason

    @pytest.mark.parametrize(
        ("days", "decision"), [(0, "allow"), (90, "allow"), (91, "ask"), (400, "ask")]
    )
    def test_prices_older_than_ninety_days_are_asked_about(
        self,
        guard_on: GuardOn,
        put_rows: PutRows,
        days: int,
        decision: str,
    ) -> None:
        put_rows(budget_row())

        verdict = guard_on(TODAY + timedelta(days=days)).judge(video_call())

        assert verdict.decision == decision

    def test_the_stale_question_names_the_oldest_row_and_asks_for_the_live_price(
        self, guard_on: GuardOn, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        verdict = guard_on(TODAY + timedelta(days=100)).judge(video_call())

        assert verdict.rule == "price_stale"
        assert "is 100 days)" in verdict.reason
        assert "check the price with get_pricing first" in verdict.reason

    def test_the_stale_question_counts_the_rows_and_names_the_oldest_of_them(
        self, guard_on: GuardOn, put_rows: PutRows
    ) -> None:
        dates = {"draft_resolution": "2026-01-01", "usd_per_second.480p": "2026-03-01"}
        put_rows(budget_row())

        verdict = guard_on(TODAY, toy_models(dates)).judge(video_call(draft=True))

        assert verdict.rule == "price_unstated"
        assert verdict.reason.endswith(
            "2 price row(s) behind this estimate are over 90 days old (the oldest, "
            "toy-video:draft_resolution, is 296 days); check the price with get_pricing first."
        )

    def test_a_question_about_a_price_holds_the_worst_case_too(
        self, guard_on: GuardOn, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        guard_on(TODAY + timedelta(days=100)).judge(video_call())

        [_, held] = rows_of(ledger.path)
        assert (held.kind, held.number("usd_reserved"), held.flag("asked")) == (
            "reserved",
            2.1,
            True,
        )


# The day the newest rows were read, so none of them is stale here.
READ_ON = date(2026, 11, 6)
LIP_SYNC = "fal-ai/sync-lipsync/v2/pro"
INSERT = "minimax/h3-max/insert-video"
EXTEND = "minimax/h3-max/extend-video"
TAKE = "https://v3.fal.media/files/zebra/take.mp4"
LINE = "https://v3.fal.media/files/zebra/line.wav"


def shipped_guard(ledger: Ledger, known: dict[str, float] | None = None) -> PreGuard:
    """The guard on the price data the plugin ships, with the lengths a caller measured."""
    estimator = Estimator(Models.load(), lambda: READ_ON, KnownLengths(known or {}))
    return PreGuard(ToolTable.load(), estimator, ledger)


def repair(endpoint: str, **fields: object) -> ToolCall:
    return tool_call("submit_job", {"endpoint_id": endpoint, "input": fields})


def held(ledger: Ledger) -> float:
    [row] = [row for row in rows_of(ledger.path) if row.kind == "reserved"]
    return row.number("usd_reserved")


@pytest.fixture
def roomy(put_rows: PutRows) -> None:
    """A budget that asks for a yes at no price these calls make, so a priced call is allowed."""
    put_rows(budget_row(50.0, confirm_above_usd=40.0))


@pytest.mark.usefixtures("roomy")
class TestTheRepairEndpoints:
    def test_a_relip_of_a_measured_take_holds_one_started_minute(self, ledger: Ledger) -> None:
        guard = shipped_guard(ledger, {TAKE: 5.04, LINE: 4.2})

        verdict = guard.judge(repair(LIP_SYNC, video_url=TAKE, audio_url=LINE))

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(5.25)

    def test_a_relip_past_a_minute_holds_two(self, ledger: Ledger) -> None:
        guard = shipped_guard(ledger, {TAKE: 61.0, LINE: 4.2})

        guard.judge(repair(LIP_SYNC, video_url=TAKE, audio_url=LINE))

        assert held(ledger) == pytest.approx(10.5)

    @pytest.mark.parametrize(
        ("known", "what"),
        [({}, "video at video_url"), ({TAKE: 5.0}, "voice at audio_url")],
        ids=["nothing measured", "voice not measured"],
    )
    def test_a_relip_with_an_input_of_unknown_length_is_denied(
        self, ledger: Ledger, known: dict[str, float], what: str
    ) -> None:
        verdict = shipped_guard(ledger, known).judge(
            repair(LIP_SYNC, video_url=TAKE, audio_url=LINE)
        )

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert verdict.reason.startswith(
            f"This input cannot be priced: the length of the {what} is not known beforehand"
        )
        assert [row.kind for row in rows_of(ledger.path)] == ["budget", "denied"]

    def test_an_insert_holds_its_generated_seconds_only(self, ledger: Ledger) -> None:
        call = repair(INSERT, video_url=TAKE, start_time=2, resume_time=3, duration=6)

        verdict = shipped_guard(ledger, {TAKE: 12.0}).judge(call)

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(6 * 0.06 * 1.05)

    @pytest.mark.parametrize(
        ("fields", "why"),
        [
            ({"reference_video_urls": [TAKE]}, "reference_video_urls is set"),
            ({"resolution": "1080p"}, "resolution '1080p' has no price"),
            ({"duration": 14}, "duration must be a number of seconds from 5 to 13"),
        ],
    )
    def test_an_insert_the_rule_cannot_price_is_denied(
        self, ledger: Ledger, fields: dict[str, object], why: str
    ) -> None:
        call = repair(INSERT, video_url=TAKE, start_time=2, resume_time=3, **fields)

        verdict = shipped_guard(ledger).judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert why in verdict.reason

    @pytest.mark.parametrize(
        ("known", "fields", "seconds"),
        [
            ({TAKE: 10.0}, {}, 15.0),
            ({}, {}, 65.0),
            ({}, {"output": "continuation"}, 6.625),
            ({TAKE: 10.0}, {"duration": 2, "resolution": "480P"}, 12.0),
        ],
        ids=["measured source", "unknown source", "continuation", "480P"],
    )
    def test_an_extension_holds_the_whole_output(
        self, ledger: Ledger, known: dict[str, float], fields: dict[str, object], seconds: float
    ) -> None:
        rate = 0.05 if fields.get("resolution") == "480P" else 0.08
        call = repair(EXTEND, video_url=TAKE, prompt="she walks on", **fields)

        verdict = shipped_guard(ledger, known).judge(call)

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(seconds * rate * 1.05)

    def test_an_extension_with_reference_audio_is_denied(self, ledger: Ledger) -> None:
        call = repair(EXTEND, video_url=TAKE, prompt="on", reference_audio_urls=[LINE])

        verdict = shipped_guard(ledger, {TAKE: 10.0}).judge(call)

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert "reference_audio_urls is set" in verdict.reason


QWEN_SPEECH = "fal-ai/qwen-3-tts/text-to-speech/1.7b"
QWEN_DESIGN = "fal-ai/qwen-3-tts/voice-design/1.7b"
QWEN_CLONE = "fal-ai/qwen-3-tts/clone-voice/1.7b"
MINIMAX_DESIGN = "fal-ai/minimax/voice-design"
REFERENCE = "https://v3.fal.media/files/zebra/me.wav"


@pytest.mark.usefixtures("roomy")
class TestTheVoiceEndpoints:
    def test_qwen_speech_holds_the_worst_case_of_its_text(self, ledger: Ledger) -> None:
        call = repair(QWEN_SPEECH, text="x" * 1000, prompt="y" * 900)

        verdict = shipped_guard(ledger).judge(call)

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(0.09 * 1.05)

    def test_qwen_voice_design_holds_the_text_and_the_description_of_the_voice(
        self, ledger: Ledger
    ) -> None:
        call = repair(QWEN_DESIGN, text="x" * 600, prompt="y" * 1400, language="English")

        verdict = shipped_guard(ledger).judge(call)

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(0.18 * 1.05)

    def test_a_clone_of_unmeasured_audio_holds_five_minutes(self, ledger: Ledger) -> None:
        verdict = shipped_guard(ledger).judge(repair(QWEN_CLONE, audio_url=REFERENCE))

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(0.004 * 1.05)

    def test_a_clone_of_measured_audio_holds_its_started_minutes(self, ledger: Ledger) -> None:
        guard = shipped_guard(ledger, {REFERENCE: 61.0})

        verdict = guard.judge(repair(QWEN_CLONE, audio_url=REFERENCE))

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx(2 * 0.0008 * 1.05)

    def test_minimax_voice_design_holds_the_voice_and_the_longest_preview(
        self, ledger: Ledger
    ) -> None:
        call = repair(MINIMAX_DESIGN, prompt="a calm voice", preview_text="x" * 500)

        verdict = shipped_guard(ledger).judge(call)

        assert verdict.decision == "allow"
        assert held(ledger) == pytest.approx((3 + 0.015) * 1.05)

    @pytest.mark.parametrize(
        ("endpoint", "fields", "why"),
        [
            (MINIMAX_DESIGN, {"prompt": "a", "preview_text": "x" * 501}, "more than the 500"),
            (QWEN_DESIGN, {"language": "English"}, "neither text nor prompt"),
            (QWEN_CLONE, {}, "has no audio_url"),
            (QWEN_SPEECH, {"prompt": "calm"}, "neither text nor inputs"),
        ],
    )
    def test_a_request_the_rule_cannot_price_is_denied(
        self, ledger: Ledger, endpoint: str, fields: dict[str, object], why: str
    ) -> None:
        verdict = shipped_guard(ledger).judge(repair(endpoint, **fields))

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert why in verdict.reason

    def test_a_clone_of_audio_longer_than_the_endpoint_takes_is_denied(
        self, ledger: Ledger
    ) -> None:
        guard = shipped_guard(ledger, {REFERENCE: 301.0})

        verdict = guard.judge(repair(QWEN_CLONE, audio_url=REFERENCE))

        assert (verdict.decision, verdict.rule) == ("deny", "unpriceable")
        assert "more than the 300 s" in verdict.reason
