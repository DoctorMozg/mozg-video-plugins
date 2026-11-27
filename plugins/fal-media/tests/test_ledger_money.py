"""What calls cost: firm charges and worst cases, the budget window, the caps, the asking."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator

import pytest
from fal_ledger_docs import event, make_entry, reserved, state_of
from falkit.ledger_entry import Budget
from falkit.ledger_events import MAX_TIME_SECONDS, Event
from falkit.ledger_money import (
    CapOverrun,
    Confirmation,
    Spend,
    Totals,
    charge_of,
    find_overrun,
    known_charge,
    local_day,
    needs_confirmation,
    remaining_usd,
    spend_of,
    totals_of,
)
from falkit.ledger_state import LedgerState

TODAY = "2026-10-24"
YESTERDAY = "2026-10-23"
LATE = 5000.0  # a moment that the fake calendar puts on today
EARLY = 100.0  # a moment that the fake calendar puts on yesterday


def fake_day(seconds: float) -> str:
    return TODAY if seconds >= 1000 else YESTERDAY


def budget(**changes: object) -> Budget:
    base: dict[str, object] = {
        "total_usd": 50.0,
        "daily_usd": None,
        "confirm_above_usd": 5.0,
        "since": None,
        "set_at": 1.0,
    }
    return Budget(**{**base, **changes})  # type: ignore[arg-type]


def spend(window: float = 0.0, today: float = 0.0) -> Spend:
    return Spend(Totals(held_usd=window), Totals(held_usd=today))


def call(
    tool_use_id: str, t: float, usd: float, *rows: Event, tool: str = "submit_job"
) -> list[Event]:
    """A reservation of the given price and the rows that followed it."""
    return [reserved(tool_use_id, t, usd_reserved=usd, tool=tool), *rows]


def state_with(budget_usd: dict[str, object] | None, *rows: Event) -> LedgerState:
    head = [] if budget_usd is None else [event("budget", 1.0, **budget_usd)]
    return state_of(*head, *rows)


class TestCharge:
    @pytest.mark.parametrize(
        "state", ["reserved", "pending", "completed", "fetched", "orphaned", "cancelled"]
    )
    def test_a_call_in_these_states_is_held_at_its_worst_case(self, state: str) -> None:
        entry = make_entry(state=state, usd_reserved=2.0)

        assert (charge_of(entry), known_charge(entry)) == (2.0, None)

    def test_a_verified_call_costs_what_was_measured(self) -> None:
        entry = make_entry(state="verified", verified_usd=1.2)

        assert (charge_of(entry), known_charge(entry)) == (1.2, 1.2)

    def test_a_verified_call_with_no_measure_stays_at_its_worst_case(self) -> None:
        entry = make_entry(state="verified")

        assert (charge_of(entry), known_charge(entry)) == (2.0, None)

    @pytest.mark.parametrize("state", ["completed", "fetched", "failed"])
    def test_a_measure_counts_only_for_a_call_that_is_verified(self, state: str) -> None:
        assert charge_of(make_entry(state=state, usd_reserved=2.0, verified_usd=1.2)) == 2.0

    def test_a_measure_of_zero_is_firm_not_missing(self) -> None:
        entry = make_entry(state="verified", verified_usd=0.0)

        assert (charge_of(entry), known_charge(entry)) == (0.0, 0.0)

    @pytest.mark.parametrize("state", ["reserved", "completed", "verified", "failed", "orphaned"])
    def test_what_a_person_settled_beats_everything_else(self, state: str) -> None:
        entry = make_entry(state=state, usd_reserved=2.0, verified_usd=1.2, settled_usd=0.7)

        assert (charge_of(entry), known_charge(entry)) == (0.7, 0.7)

    def test_a_settled_zero_is_firm(self) -> None:
        entry = make_entry(state="orphaned", settled_usd=0.0)

        assert (charge_of(entry), known_charge(entry)) == (0.0, 0.0)

    @pytest.mark.parametrize("kind", ["validation", "server", "auth", "lock", "content_policy"])
    def test_a_submit_turned_away_clearly_costs_nothing_and_that_is_firm(self, kind: str) -> None:
        entry = make_entry(state="failed", error_phase="call", error_kind=kind)

        assert (charge_of(entry), known_charge(entry)) == (0.0, 0.0)

    @pytest.mark.parametrize("kind", ["timeout", "unclassified"])
    def test_a_submit_that_ended_in_doubt_stays_at_its_worst_case(self, kind: str) -> None:
        entry = make_entry(state="failed", error_phase="call", error_kind=kind)

        assert (charge_of(entry), known_charge(entry)) == (2.0, None)

    @pytest.mark.parametrize("state", ["failed", "refused"])
    def test_an_error_on_the_result_of_a_job_that_ran_stays_at_its_worst_case(
        self, state: str
    ) -> None:
        entry = make_entry(state=state, error_phase="result", error_kind="content_policy")

        assert (charge_of(entry), known_charge(entry)) == (2.0, None)

    def test_a_synchronous_run_that_failed_for_any_reason_but_a_bad_request_is_held(self) -> None:
        held = make_entry(tool="run_model", state="failed", error_phase="call", error_kind="server")
        free = make_entry(
            tool="run_model", state="failed", error_phase="call", error_kind="validation"
        )

        assert (charge_of(held), charge_of(free)) == (2.0, 0.0)

    def test_a_released_call_costs_nothing_and_that_is_firm(self) -> None:
        state = state_of(reserved(usd_reserved=2.0), event("released", 110.0))

        entry = state.entries["toolu_1"]
        assert (charge_of(entry), known_charge(entry)) == (0.0, 0.0)


class TestSpendOf:
    def test_an_empty_ledger_has_spent_nothing(self) -> None:
        assert spend_of(LedgerState(), TODAY, fake_day) == Spend(Totals(), Totals())

    def test_held_and_charged_money_are_kept_apart(self) -> None:
        rows = [
            *call("toolu_1", LATE, 2.0),
            *call("toolu_2", LATE, 3.0, event("settled", LATE, tool_use_id="toolu_2", usd=1.25)),
        ]

        result = spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day)

        assert result.window == Totals(held_usd=2.0, charged_usd=1.25)
        assert result.window.usd == 3.25

    def test_today_is_the_part_of_the_window_that_started_today(self) -> None:
        rows = [*call("toolu_1", EARLY, 2.0), *call("toolu_2", LATE, 3.0)]

        result = spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day)

        assert (result.window.usd, result.today.usd) == (5.0, 3.0)

    def test_today_keeps_held_and_charged_money_apart_as_the_window_does(self) -> None:
        rows = [
            *call("toolu_1", LATE, 2.0),
            *call("toolu_2", LATE, 3.0, event("settled", LATE, tool_use_id="toolu_2", usd=1.25)),
            *call("toolu_3", EARLY, 4.0),
        ]

        result = spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day)

        assert result.today == Totals(held_usd=2.0, charged_usd=1.25)
        assert result.window == Totals(held_usd=6.0, charged_usd=1.25)

    def test_calls_before_the_start_of_the_budget_do_not_count(self) -> None:
        rows = [*call("toolu_1", EARLY, 2.0), *call("toolu_2", LATE, 3.0)]

        result = spend_of(state_with({"total_usd": 50, "since": TODAY}, *rows), TODAY, fake_day)

        assert (result.window.usd, result.today.usd) == (3.0, 3.0)

    def test_a_call_on_the_day_the_budget_starts_counts(self) -> None:
        rows = call("toolu_1", EARLY, 2.0)

        result = spend_of(state_with({"total_usd": 50, "since": YESTERDAY}, *rows), TODAY, fake_day)

        assert result.window.usd == 2.0

    def test_a_budget_that_starts_in_the_future_counts_nothing_yet(self) -> None:
        rows = call("toolu_1", LATE, 2.0)

        result = spend_of(
            state_with({"total_usd": 50, "since": "2026-12-01"}, *rows), TODAY, fake_day
        )

        assert result == Spend(Totals(), Totals())

    def test_without_a_budget_every_call_counts(self) -> None:
        rows = [*call("toolu_1", EARLY, 2.0), *call("toolu_2", LATE, 3.0)]

        assert spend_of(state_with(None, *rows), TODAY, fake_day).window.usd == 5.0

    def test_calls_that_cost_nothing_add_nothing_but_are_firm(self) -> None:
        rows = call("toolu_1", LATE, 2.0, event("released", LATE, tool_use_id="toolu_1"))

        result = spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day)

        assert result.window == Totals(held_usd=0.0, charged_usd=0.0)

    def test_sums_do_not_carry_float_noise(self) -> None:
        rows = [
            *call("toolu_1", LATE, 0.1),
            *call("toolu_2", LATE, 0.2),
            *call("toolu_3", LATE, 0.3),
        ]

        result = spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day)

        assert result.window.held_usd == 0.6
        assert result.window.usd == 0.6

    def test_the_sum_keeps_micro_dollars(self) -> None:
        rows = call("toolu_1", LATE, 0.000001)

        assert (
            spend_of(state_with({"total_usd": 50}, *rows), TODAY, fake_day).window.usd == 0.000001
        )


class TestTotals:
    def test_the_total_is_held_plus_charged_without_float_noise(self) -> None:
        assert Totals(held_usd=0.1, charged_usd=0.2).usd == 0.3


class TestTotalsOf:
    def test_nothing_costs_nothing(self) -> None:
        assert totals_of([]) == Totals()

    def test_an_empty_sum_is_still_a_float_for_the_documents_that_print_it(self) -> None:
        found = totals_of([])

        assert (type(found.held_usd), type(found.charged_usd)) == (float, float)

    def test_a_firm_charge_is_charged_and_a_worst_case_is_held(self) -> None:
        verified = make_entry(state="verified", verified_usd=0.25, usd_reserved=2.0)
        waiting = make_entry(tool_use_id="t2", state="pending", usd_reserved=1.5)

        assert totals_of([verified, waiting]) == Totals(held_usd=1.5, charged_usd=0.25)

    def test_a_call_turned_away_before_any_work_is_a_firm_nothing(self) -> None:
        turned_away = make_entry(state="failed", error_phase="call", error_kind="validation")

        assert totals_of([turned_away]) == Totals(held_usd=0.0, charged_usd=0.0)

    def test_a_refusal_after_the_work_still_holds_the_worst_case(self) -> None:
        refused = make_entry(state="refused", error_phase="result", usd_reserved=2.0)

        assert totals_of([refused]) == Totals(held_usd=2.0)

    def test_a_figure_set_by_a_person_is_charged_whatever_the_state(self) -> None:
        settled = make_entry(state="orphaned", settled_usd=0.75, usd_reserved=2.0)

        assert totals_of([settled]) == Totals(charged_usd=0.75)

    def test_the_sums_are_rounded_to_the_precision_of_the_money(self) -> None:
        held = [make_entry(tool_use_id=f"h{n}", usd_reserved=0.1) for n in range(3)]
        charged = [
            make_entry(tool_use_id=f"c{n}", state="verified", verified_usd=0.1) for n in range(3)
        ]

        assert totals_of(held + charged) == Totals(held_usd=0.3, charged_usd=0.3)

    def test_calls_may_come_from_any_iterable(self) -> None:
        calls = (make_entry(tool_use_id=f"t{n}", usd_reserved=1.0) for n in range(2))

        assert totals_of(calls) == Totals(held_usd=2.0)


class TestFindOverrun:
    def test_a_call_that_ends_exactly_at_the_cap_fits(self) -> None:
        assert find_overrun(budget(total_usd=10.0), spend(window=6.0), 4.0) is None

    def test_one_micro_dollar_over_the_cap_does_not(self) -> None:
        overrun = find_overrun(budget(total_usd=10.0), spend(window=6.0), 4.000001)

        assert overrun is not None
        assert (overrun.cap, overrun.limit_usd, overrun.cost_usd) == ("total", 10.0, 4.000001)
        assert overrun.would_be_usd == 10.000001

    def test_float_noise_in_the_sum_does_not_break_a_cap(self) -> None:
        held = Spend(Totals(held_usd=0.1, charged_usd=0.2), Totals())

        assert find_overrun(budget(total_usd=1.0), held, 0.7) is None

    def test_a_cap_is_not_broken_by_float_noise_in_the_sum_of_spend_and_cost(self) -> None:
        assert find_overrun(budget(total_usd=0.3), spend(window=0.1), 0.2) is None
        assert find_overrun(budget(total_usd=100.0, daily_usd=0.3), spend(today=0.1), 0.2) is None

    def test_the_daily_cap_is_judged_on_today_even_when_the_window_is_larger(self) -> None:
        assert (
            find_overrun(
                budget(total_usd=100.0, daily_usd=10.0), spend(window=20.0, today=1.0), 2.0
            )
            is None
        )

    def test_the_overrun_carries_what_is_held_and_what_is_charged(self) -> None:
        both = Spend(Totals(held_usd=4.0, charged_usd=5.0), Totals())

        overrun = find_overrun(budget(total_usd=10.0), both, 2.0)

        assert overrun == CapOverrun("total", 10.0, Totals(held_usd=4.0, charged_usd=5.0), 2.0)

    def test_the_daily_cap_counts_only_today(self) -> None:
        overrun = find_overrun(
            budget(total_usd=100.0, daily_usd=10.0), spend(window=20.0, today=8.0), 3.0
        )

        assert overrun is not None
        assert (overrun.cap, overrun.limit_usd, overrun.spent.usd) == ("daily", 10.0, 8.0)

    def test_a_call_that_ends_exactly_at_the_daily_cap_fits(self) -> None:
        assert find_overrun(budget(total_usd=100.0, daily_usd=10.0), spend(today=8.0), 2.0) is None

    def test_a_call_that_breaks_both_caps_is_reported_for_the_total(self) -> None:
        overrun = find_overrun(
            budget(total_usd=10.0, daily_usd=5.0), spend(window=9.0, today=4.0), 3.0
        )

        assert overrun is not None
        assert overrun.cap == "total"

    def test_no_daily_cap_means_no_daily_limit(self) -> None:
        assert (
            find_overrun(
                budget(total_usd=100.0, daily_usd=None), spend(window=1.0, today=99.0), 1.0
            )
            is None
        )

    def test_a_free_call_fits_at_the_cap_but_not_over_it(self) -> None:
        assert find_overrun(budget(total_usd=10.0), spend(window=10.0), 0.0) is None
        assert find_overrun(budget(total_usd=10.0), spend(window=10.5), 0.0) is not None

    @pytest.mark.parametrize("cost", [-0.01, float("nan"), float("inf"), "3", None, True])
    def test_a_cost_that_is_no_amount_is_refused(self, cost: object) -> None:
        with pytest.raises(ValueError, match="cost_usd must be a number, 0 or more"):
            find_overrun(budget(), spend(), cost)  # type: ignore[arg-type]


class TestRemaining:
    def test_the_total_cap_leaves_what_has_not_been_spent(self) -> None:
        assert remaining_usd(budget(total_usd=50.0), spend(window=12.5)) == 37.5

    def test_the_daily_cap_wins_when_it_leaves_less(self) -> None:
        assert (
            remaining_usd(budget(total_usd=50.0, daily_usd=10.0), spend(window=12.5, today=7.0))
            == 3.0
        )

    def test_the_total_cap_wins_when_it_leaves_less(self) -> None:
        assert (
            remaining_usd(budget(total_usd=50.0, daily_usd=10.0), spend(window=48.0, today=1.0))
            == 2.0
        )

    def test_the_rest_carries_no_float_noise(self) -> None:
        assert remaining_usd(budget(total_usd=0.3), spend(window=0.1)) == 0.2

    def test_a_budget_that_was_lowered_below_the_spend_leaves_less_than_nothing(self) -> None:
        assert remaining_usd(budget(total_usd=10.0), spend(window=12.0)) == -2.0


class TestNeedsConfirmation:
    def test_a_call_at_the_threshold_asks(self) -> None:
        asked = needs_confirmation(budget(total_usd=500.0, confirm_above_usd=5.0), spend(), 5.0)

        assert asked == Confirmation("threshold", 5.0, 500.0)

    def test_a_call_just_under_the_threshold_does_not(self) -> None:
        assert (
            needs_confirmation(budget(total_usd=500.0, confirm_above_usd=5.0), spend(), 4.999999)
            is None
        )

    def test_a_call_over_half_of_what_remains_asks(self) -> None:
        asked = needs_confirmation(
            budget(total_usd=50.0, confirm_above_usd=9.0), spend(window=40.0), 5.5
        )

        assert asked == Confirmation("share", 5.0, 10.0)

    def test_a_call_of_exactly_half_of_what_remains_does_not(self) -> None:
        assert (
            needs_confirmation(
                budget(total_usd=50.0, confirm_above_usd=9.0), spend(window=40.0), 5.0
            )
            is None
        )

    def test_half_is_taken_of_the_smaller_cap(self) -> None:
        asked = needs_confirmation(
            budget(total_usd=50.0, daily_usd=10.0), spend(window=1.0, today=6.0), 2.5
        )

        assert asked == Confirmation("share", 2.0, 4.0)

    def test_the_threshold_is_named_first_when_both_reasons_hold(self) -> None:
        asked = needs_confirmation(
            budget(total_usd=20.0, confirm_above_usd=5.0), spend(window=10.0), 8.0
        )

        assert asked is not None
        assert asked.reason == "threshold"

    def test_a_small_call_with_plenty_left_goes_through(self) -> None:
        assert needs_confirmation(budget(total_usd=50.0), spend(window=1.0), 1.0) is None

    def test_a_threshold_of_zero_asks_about_everything(self) -> None:
        assert needs_confirmation(budget(confirm_above_usd=0.0), spend(), 0.0) is not None

    @pytest.mark.parametrize("cost", [-1, float("nan"), "5", None])
    def test_a_cost_that_is_no_amount_is_refused(self, cost: object) -> None:
        with pytest.raises(ValueError, match="cost_usd must be a number, 0 or more"):
            needs_confirmation(budget(), spend(), cost)  # type: ignore[arg-type]


@pytest.fixture
def in_zone() -> Iterator[Callable[[str], None]]:
    original = os.environ.get("TZ")

    def use(zone: str) -> None:
        os.environ["TZ"] = zone
        time.tzset()

    yield use
    if original is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = original
    time.tzset()


class TestLocalDay:
    MOMENT = 1_700_000_000.0  # 2023-11-14 22:13:20 UTC

    @pytest.mark.parametrize(
        ("zone", "day"),
        [("UTC0", "2023-11-14"), ("UTC-14", "2023-11-15"), ("UTC+11", "2023-11-14")],
        ids=["utc", "far east, already tomorrow", "far west"],
    )
    def test_the_day_is_the_one_on_the_calendar_of_the_machine(
        self, in_zone: Callable[[str], None], zone: str, day: str
    ) -> None:
        in_zone(zone)

        assert local_day(self.MOMENT) == day

    def test_midnight_belongs_to_the_new_day(self, in_zone: Callable[[str], None]) -> None:
        in_zone("UTC0")

        assert local_day(1_700_006_400.0) == "2023-11-15"
        assert local_day(1_700_006_399.0) == "2023-11-14"

    @pytest.mark.parametrize("zone", ["UTC-14", "UTC+12", "UTC0"])
    def test_the_latest_time_a_row_may_carry_still_has_a_day_in_every_zone(
        self, in_zone: Callable[[str], None], zone: str
    ) -> None:
        in_zone(zone)

        assert local_day(MAX_TIME_SECONDS) in {"9998-12-31", "9999-01-01"}
