"""`falkit budget` at the edges of the caps, and with a damaged ledger."""

from __future__ import annotations

import pytest
from fal_budget_docs import DAY, TODAY, call, verified
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, document_of, file_bytes, run
from fal_ledger_docs import NOON, PutRaw, PutRows, budget_row, utc_day
from falkit.budget_cli import BudgetCommand
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger


@pytest.fixture
def command(ledger: Ledger) -> BudgetCommand:
    return BudgetCommand(lambda: ledger)


class TestTheCapsAtTheBoundary:
    @pytest.mark.parametrize(
        ("spent", "total_line"),
        [
            (9.0, "total: cap $10.00, left $1.00; charged $9.00, held $0.00"),
            (9.99, "total: cap $10.00, left $0.01; charged $9.99, held $0.00"),
            (10.0, "total: cap $10.00, left $0.00; charged $10.00, held $0.00"),
            (10.01, "total: cap $10.00, over it by $0.01; charged $10.01, held $0.00"),
            (25.0, "total: cap $10.00, over it by $15.00; charged $25.00, held $0.00"),
        ],
    )
    def test_the_total_cap_at_and_around_the_limit(
        self, command: BudgetCommand, put_rows: PutRows, spent: float, total_line: str
    ) -> None:
        put_rows(budget_row(10.0), *verified(spent))

        assert run(command, "show").out.splitlines()[1] == total_line

    @pytest.mark.parametrize(
        ("spent", "guard"),
        [
            (9.99, "guard: billable calls go on; up to $0.01 can still be reserved"),
            (10.0, "guard: every billable call is denied: the total cap of $10.00 is used up"),
            (10.01, "guard: every billable call is denied: the total cap of $10.00 is used up"),
        ],
    )
    def test_the_guard_line_agrees_with_the_cap_at_the_limit(
        self, command: BudgetCommand, put_rows: PutRows, spent: float, guard: str
    ) -> None:
        put_rows(budget_row(10.0), *verified(spent))

        assert run(command, "show").out.splitlines()[-1].startswith(guard)

    @pytest.mark.parametrize(
        ("spent", "today_line"),
        [
            (3.99, f"today {TODAY}: cap $4.00, left $0.01; charged $3.99, held $0.00"),
            (4.0, f"today {TODAY}: cap $4.00, left $0.00; charged $4.00, held $0.00"),
            (4.5, f"today {TODAY}: cap $4.00, over it by $0.50; charged $4.50, held $0.00"),
        ],
    )
    def test_the_daily_cap_at_and_around_the_limit(
        self, command: BudgetCommand, put_rows: PutRows, spent: float, today_line: str
    ) -> None:
        put_rows(budget_row(50.0, daily_usd=4.0), *verified(spent))

        assert run(command, "show").out.splitlines()[2] == today_line

    def test_the_spend_of_an_earlier_day_counts_against_the_total_not_the_daily_cap(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(10.0, daily_usd=4.0), *verified(6.0, days_ago=1))

        lines = run(command, "show").out.splitlines()

        assert lines[1] == "total: cap $10.00, left $4.00; charged $6.00, held $0.00"
        assert lines[2] == f"today {TODAY}: cap $4.00, left $4.00; charged $0.00, held $0.00"

    def test_the_smaller_of_the_two_caps_limits_what_may_still_be_reserved(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(10.0, daily_usd=4.0), *verified(6.0, days_ago=1), *call("t2", "pending")
        )

        assert (
            run(command, "show")
            .out.splitlines()[-1]
            .startswith("guard: billable calls go on; up to $2.00")
        )

    @pytest.mark.parametrize(
        ("since_days_ago", "total_line"),
        [
            (0, "total: cap $10.00, left $10.00; charged $0.00, held $0.00"),
            (1, "total: cap $10.00, left $6.00; charged $4.00, held $0.00"),
            (2, "total: cap $10.00, left $6.00; charged $4.00, held $0.00"),
        ],
    )
    def test_the_window_starts_on_the_day_given_and_includes_that_day(
        self, command: BudgetCommand, put_rows: PutRows, since_days_ago: int, total_line: str
    ) -> None:
        since = utc_day(NOON - DAY * since_days_ago)
        put_rows(budget_row(10.0, since=since), *verified(4.0, days_ago=1))

        assert run(command, "show").out.splitlines()[1] == total_line

    def test_a_call_before_the_window_is_not_counted_at_all(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        since = utc_day(NOON - DAY)
        put_rows(budget_row(10.0, since=since), *verified(99.0, days_ago=3))

        assert run(command, "show").out.splitlines()[1] == (
            "total: cap $10.00, left $10.00; charged $0.00, held $0.00"
        )


class TestADamagedLedger:
    def test_set_is_refused_and_the_file_is_left_alone(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(20.0))
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = run(command, "set", "--total", "30")

        assert result.status == EXIT_REFUSED
        assert "damaged line(s)" in result.err
        assert "nothing was written" in result.err
        assert file_bytes(ledger) == before

    def test_show_tells_what_can_be_read_and_ends_with_an_error(
        self, command: BudgetCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(20.0), *verified(3.0))
        put_raw(GARBAGE)

        result = run(command, "show")

        assert result.status == EXIT_FAILED
        assert (
            result.out.splitlines()[1]
            == "total: cap $20.00, left $17.00; charged $3.00, held $0.00"
        )
        assert (
            result.out.splitlines()[-1]
            == "guard: every billable call is denied: the ledger has 1 damaged line(s)"
        )
        assert "so what is shown may be incomplete" in result.err

    def test_show_json_names_the_damaged_line(
        self, command: BudgetCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(20.0))
        put_raw(GARBAGE)

        result = run(command, "show", "--json")

        ledger_part = document_of(result)["ledger"]
        assert isinstance(ledger_part, dict)
        assert [line["line"] for line in ledger_part["damaged_lines"]] == [2]
        assert result.status == EXIT_FAILED

    def test_a_cut_off_last_row_is_told_but_is_no_error_for_show_or_set(
        self, command: BudgetCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(20.0))
        put_raw(CUT_OFF)

        shown = run(command, "show")
        written = run(command, "set", "--total", "30")

        assert (shown.status, written.status) == (EXIT_OK, EXIT_OK)
        assert "a cut-off last row" in shown.err
