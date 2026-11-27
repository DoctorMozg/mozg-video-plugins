"""What the guard would do with the next billable call, and how a damaged ledger is told."""

from __future__ import annotations

import io

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, strikes
from fal_ledger_docs import (
    ENDPOINT,
    NOON,
    budget_row,
    encoded,
    event,
    reserved,
    state_of,
    utc_day,
)
from fal_plan_docs import Call
from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.config import BREAKER_STRIKES
from falkit.ledger_events import Event
from falkit.ledger_money import spend_of
from falkit.ledger_report_guard import (
    MAX_LINES_NAMED,
    Closed,
    Open,
    Outlook,
    damage_document,
    damage_notice,
    damage_status,
    damage_summary,
    outlook_document,
    outlook_of,
    outlook_text,
    report_damage,
)
from falkit.ledger_state import LedgerState

TODAY = utc_day(NOON)


def spent(amount: float, days_ago: int = 0, tool_use_id: str = "c1") -> list[Event]:
    """A verified call that cost this much, started that many days before the test clock."""
    started = NOON - 86_400 * days_ago - 60
    call = Call(tool_use_id, ENDPOINT, {"prompt": tool_use_id}, charged_usd=amount, started=started)
    return call.rows()


def outlook_after(*rows: Event) -> Outlook:
    state = state_of(*rows)
    return outlook_of(state, spend_of(state, TODAY, utc_day))


def damaged(count: int, *rows: Event) -> LedgerState:
    return LedgerState.replay(encoded(*rows) + GARBAGE * count)


class TestWhatTheGuardAllows:
    def test_with_no_budget_every_billable_call_is_denied(self) -> None:
        assert outlook_after() == Closed(("no budget is set",))

    def test_with_a_budget_a_call_may_cost_what_is_left(self) -> None:
        assert outlook_after(budget_row(50.0)) == Open(50.0, 5.0)

    def test_the_confirmation_threshold_is_the_one_that_was_set(self) -> None:
        assert outlook_after(budget_row(50.0, confirm_above_usd=0.5)) == Open(50.0, 0.5)

    def test_what_is_left_is_the_smaller_of_the_two_caps(self) -> None:
        assert outlook_after(budget_row(50.0, daily_usd=8.0), *spent(3.0)) == Open(5.0, 5.0)

    def test_the_total_can_be_the_smaller_one(self) -> None:
        assert outlook_after(budget_row(10.0, daily_usd=8.0), *spent(3.0, days_ago=2)) == Open(
            7.0, 5.0
        )

    def test_one_cent_below_the_total_cap_a_cent_may_still_be_reserved(self) -> None:
        assert outlook_after(budget_row(10.0), *spent(9.99)) == Open(0.01, 5.0)

    def test_exactly_at_the_total_cap_nothing_may_be_reserved(self) -> None:
        assert outlook_after(budget_row(10.0), *spent(10.0)) == Closed(
            ("the total cap of $10.00 is used up",)
        )

    def test_above_the_total_cap_nothing_may_be_reserved(self) -> None:
        assert isinstance(outlook_after(budget_row(10.0), *spent(10.000001)), Closed)

    def test_money_spent_on_earlier_days_uses_up_the_total_cap(self) -> None:
        assert outlook_after(budget_row(10.0), *spent(10.0, days_ago=2)) == Closed(
            ("the total cap of $10.00 is used up",)
        )

    def test_exactly_at_the_daily_cap_nothing_may_be_reserved_today(self) -> None:
        assert outlook_after(budget_row(50.0, daily_usd=4.0), *spent(4.0)) == Closed(
            ("today's daily cap of $4.00 is used up",)
        )

    def test_the_spend_of_an_earlier_day_does_not_use_up_the_daily_cap(self) -> None:
        assert outlook_after(budget_row(50.0, daily_usd=4.0), *spent(4.0, days_ago=1)) == Open(
            4.0, 5.0
        )

    def test_the_spend_before_the_start_of_the_window_is_not_counted(self) -> None:
        since = utc_day(NOON - 86_400)

        assert outlook_after(budget_row(10.0, since=since), *spent(10.0, days_ago=3)) == Open(
            10.0, 5.0
        )

    def test_both_caps_used_up_are_both_named_the_total_first(self) -> None:
        found = outlook_after(budget_row(4.0, daily_usd=4.0), *spent(4.0))

        assert found == Closed(
            ("the total cap of $4.00 is used up", "today's daily cap of $4.00 is used up")
        )

    def test_a_worst_case_that_is_only_held_counts_against_the_caps(self) -> None:
        rows = [budget_row(5.0), reserved("held", NOON - 10, usd_reserved=5.0)]

        assert outlook_after(*rows) == Closed(("the total cap of $5.00 is used up",))


class TestWhatStopsTheGuard:
    def test_an_open_breaker_denies_every_call(self) -> None:
        found = outlook_after(budget_row(50.0), *strikes(BREAKER_STRIKES))

        assert found == Closed((f"the breaker is open after {BREAKER_STRIKES} failures in a row",))

    def test_one_failure_less_than_the_strikes_does_not(self) -> None:
        assert isinstance(outlook_after(budget_row(50.0), *strikes(BREAKER_STRIKES - 1)), Open)

    def test_a_reset_closes_the_breaker_again(self) -> None:
        rows = [budget_row(50.0), *strikes(BREAKER_STRIKES), event("breaker", NOON - 1)]

        assert isinstance(outlook_after(*rows), Open)

    def test_damaged_lines_deny_every_call_even_with_a_budget_to_spend(self) -> None:
        state = damaged(2, budget_row(50.0))

        found = outlook_of(state, spend_of(state, TODAY, utc_day))

        assert found == Closed(("the ledger has 2 damaged line(s)",))

    def test_a_cut_off_last_row_alone_does_not(self) -> None:
        state = LedgerState.replay(encoded(budget_row(50.0)) + CUT_OFF)

        assert isinstance(outlook_of(state, spend_of(state, TODAY, utc_day)), Open)

    def test_the_reasons_come_in_the_order_the_guard_looks_for_them(self) -> None:
        rows = [budget_row(4.0), *spent(4.0), *strikes(BREAKER_STRIKES)]
        state = LedgerState.replay(encoded(*rows) + GARBAGE)

        found = outlook_of(state, spend_of(state, TODAY, utc_day))

        assert found == Closed(
            (
                "the ledger has 1 damaged line(s)",
                f"the breaker is open after {BREAKER_STRIKES} failures in a row",
                "the total cap of $4.00 is used up",
            )
        )

    def test_no_budget_and_a_breaker_are_both_named(self) -> None:
        found = outlook_after(*strikes(BREAKER_STRIKES))

        assert isinstance(found, Closed)
        assert found.blockers[0] == "no budget is set"
        assert len(found.blockers) == 2


class TestHowTheOutlookIsTold:
    def test_an_open_guard_says_how_much_may_be_reserved_and_where_it_asks(self) -> None:
        text = outlook_text(Open(34.7, 5.0))

        assert text == (
            "guard: billable calls go on; up to $34.70 can still be reserved, "
            "and a call of $5.00 or more, or over half of what is left, asks first"
        )

    def test_a_closed_guard_lists_every_reason(self) -> None:
        text = outlook_text(Closed(("no budget is set", "the breaker is open after 3 failures")))

        assert text == (
            "guard: every billable call is denied: no budget is set; "
            "the breaker is open after 3 failures"
        )

    def test_the_json_of_an_open_guard(self) -> None:
        assert outlook_document(Open(34.7, 5.0)) == {
            "open": True,
            "remaining_usd": 34.7,
            "confirm_above_usd": 5.0,
        }

    def test_the_json_of_a_closed_guard(self) -> None:
        assert outlook_document(Closed(("no budget is set",))) == {
            "open": False,
            "blockers": ["no budget is set"],
        }


class TestTellingTheDamage:
    def test_a_whole_ledger_has_nothing_to_tell(self) -> None:
        state = state_of(budget_row(50.0))

        assert damage_summary(state) is None
        assert damage_document(state) == {"damaged_lines": [], "cut_off_row": None}

    def test_one_damaged_line_is_named_by_its_number(self) -> None:
        state = LedgerState.replay(encoded(budget_row(50.0)) + GARBAGE)

        assert damage_summary(state) == "the ledger has 1 damaged line(s) (line 2)"

    def test_several_damaged_lines_are_named_by_their_numbers(self) -> None:
        assert damage_summary(damaged(3)) == "the ledger has 3 damaged line(s) (lines 1, 2, 3)"

    def test_as_many_lines_as_may_be_named_leave_nothing_to_count(self) -> None:
        found = damage_summary(damaged(MAX_LINES_NAMED))

        assert found == (f"the ledger has {MAX_LINES_NAMED} damaged line(s) (lines 1, 2, 3, 4, 5)")

    def test_a_long_list_of_numbers_is_cut_and_counted(self) -> None:
        extra = 3

        found = damage_summary(damaged(MAX_LINES_NAMED + extra))

        assert found == (
            f"the ledger has {MAX_LINES_NAMED + extra} damaged line(s) "
            f"(lines 1, 2, 3, 4, 5 and {extra} more)"
        )

    def test_a_cut_off_last_row_is_told_apart_from_a_damaged_line(self) -> None:
        state = LedgerState.replay(encoded(budget_row(50.0)) + CUT_OFF)

        assert damage_summary(state) == "the ledger has a cut-off last row (line 2)"

    def test_both_are_told_in_one_line(self) -> None:
        state = LedgerState.replay(GARBAGE + CUT_OFF)

        assert damage_summary(state) == (
            "the ledger has 1 damaged line(s) (line 1) and a cut-off last row (line 2)"
        )

    def test_the_document_lists_each_line_with_its_size_and_hash(self) -> None:
        state = LedgerState.replay(GARBAGE + CUT_OFF)

        found = damage_document(state)
        torn = state.torn_tail
        assert torn is not None
        assert found["damaged_lines"] == [
            {
                "line": 1,
                "bytes": len(GARBAGE) - 1,
                "sha256": state.damaged[0].sha256,
                "reason": state.damaged[0].reason,
            }
        ]
        assert found["cut_off_row"] == {
            "line": 2,
            "bytes": len(CUT_OFF),
            "sha256": torn.sha256,
            "reason": torn.reason,
        }

    def test_the_address_inside_a_reason_loses_its_query(self) -> None:
        row = b'{"v":1,"kind":"settled","t":1,"tool_use_id":"x",'
        row += b'"usd":"https://f.ai/a?sig=SECRET1234"}\n'

        found = damage_document(LedgerState.replay(row))

        assert "SECRET1234" not in str(found)
        assert "https://f.ai/a" in str(found)

    def test_a_whole_ledger_has_no_notice(self) -> None:
        assert damage_notice(state_of(budget_row(50.0))) is None

    @pytest.mark.parametrize(
        ("rows", "told"),
        [(GARBAGE, "1 damaged line(s) (line 1)"), (CUT_OFF, "a cut-off last row (line 1)")],
        ids=["damaged line", "cut-off row"],
    )
    def test_a_reader_is_told_what_it_shows_may_be_incomplete_and_where_to_look(
        self, rows: bytes, told: str
    ) -> None:
        assert damage_notice(LedgerState.replay(rows)) == (
            f"the ledger has {told}, so what is shown may be incomplete. "
            "falkit never repairs the ledger: run `falkit doctor`"
        )

    @pytest.mark.parametrize(
        ("rows", "status"),
        [(b"", EXIT_OK), (GARBAGE, EXIT_FAILED), (CUT_OFF, EXIT_OK)],
        ids=["whole", "damaged", "cut off only"],
    )
    def test_a_command_that_only_reads_fails_for_a_damaged_line_not_for_a_cut_off_row(
        self, rows: bytes, status: int
    ) -> None:
        assert damage_status(LedgerState.replay(rows)) == status

    @pytest.mark.parametrize(
        ("rows", "status", "told"),
        [
            (b"", EXIT_OK, ""),
            (GARBAGE, EXIT_FAILED, "falkit: the ledger has 1 damaged line(s) (line 1)"),
            (CUT_OFF, EXIT_OK, "falkit: the ledger has a cut-off last row (line 1)"),
        ],
        ids=["whole", "damaged", "cut off only"],
    )
    def test_a_reader_puts_the_notice_on_its_error_stream_and_takes_the_status_from_it(
        self, rows: bytes, status: int, told: str
    ) -> None:
        err = io.StringIO()

        found = report_damage(LedgerState.replay(rows), err)

        assert found == status
        assert err.getvalue().startswith(told)

    def test_the_notice_is_one_line_ended_by_a_newline(self) -> None:
        err = io.StringIO()

        report_damage(LedgerState.replay(GARBAGE), err)

        assert err.getvalue().count("\n") == 1
        assert err.getvalue().endswith("run `falkit doctor`\n")

    def test_a_whole_ledger_writes_nothing(self) -> None:
        err = io.StringIO()

        report_damage(state_of(budget_row(50.0)), err)

        assert err.getvalue() == ""
