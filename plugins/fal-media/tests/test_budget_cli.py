"""`falkit budget`: the caps are set as a whole, replaced on purpose, read from the command."""

from __future__ import annotations

import logging

import pytest
from fal_budget_docs import DAY, verified
from fal_ledger_cli_docs import file_bytes, rows_of_kind, run
from fal_ledger_docs import NOON, PutRows, budget_row, utc_day
from falkit.budget_cli import BudgetCommand
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger


@pytest.fixture
def command(ledger: Ledger) -> BudgetCommand:
    return BudgetCommand(lambda: ledger)


class TestSettingTheCaps:
    def test_a_total_alone_writes_one_row_with_the_default_threshold_written_out(
        self, command: BudgetCommand, ledger: Ledger
    ) -> None:
        result = run(command, "set", "--total", "50")

        assert (result.status, result.err) == (EXIT_OK, "")
        rows = rows_of_kind(ledger, "budget")
        assert [dict(row.fields) for row in rows] == [{"total_usd": 50.0, "confirm_above_usd": 5.0}]

    def test_it_says_what_was_set_and_what_the_guard_allows_now(
        self, command: BudgetCommand
    ) -> None:
        result = run(command, "set", "--total", "50")

        assert result.out.splitlines() == [
            "budget set: total $50.00, no daily cap, asks first from $5.00, counting every call",
            "guard: billable calls go on; up to $50.00 can still be reserved, "
            "and a call of $5.00 or more, or over half of what is left, asks first",
        ]

    def test_every_cap_is_written_and_told(self, command: BudgetCommand, ledger: Ledger) -> None:
        result = run(
            command,
            "set",
            "--total",
            "50",
            "--daily",
            "10.5",
            "--confirm-above",
            "2.5",
            "--since",
            "2026-10-01",
        )

        assert [dict(row.fields) for row in rows_of_kind(ledger, "budget")] == [
            {"total_usd": 50.0, "daily_usd": 10.5, "confirm_above_usd": 2.5, "since": "2026-10-01"}
        ]
        assert result.out.splitlines()[0] == (
            "budget set: total $50.00, daily $10.50, asks first from $2.50, "
            "counting calls from 2026-10-01"
        )

    def test_the_ledger_replays_to_the_caps_that_were_set(
        self, command: BudgetCommand, ledger: Ledger
    ) -> None:
        run(command, "set", "--total", "50", "--daily", "10", "--since", "2026-10-01")

        budget = ledger.snapshot().budget
        assert budget is not None
        assert (budget.total_usd, budget.daily_usd, budget.confirm_above_usd, budget.since) == (
            50.0,
            10.0,
            5.0,
            "2026-10-01",
        )
        assert budget.set_at == NOON

    def test_a_threshold_of_zero_makes_every_call_ask(
        self, command: BudgetCommand, ledger: Ledger
    ) -> None:
        run(command, "set", "--total", "50", "--confirm-above", "0")

        budget = ledger.snapshot().budget
        assert budget is not None
        assert budget.confirm_above_usd == 0.0

    def test_the_budget_set_is_logged(
        self, command: BudgetCommand, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.budget_cli"):
            run(command, "set", "--total", "50")

        assert "budget set: total $50.00, no daily cap" in caplog.text


class TestReplacingABudget:
    def test_the_new_budget_replaces_the_earlier_one_as_a_whole(
        self, command: BudgetCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(
            budget_row(20.0, daily_usd=8.0, confirm_above_usd=1.0, since="2026-09-01"),
        )

        result = run(command, "set", "--total", "30")

        budget = ledger.snapshot().budget
        assert budget is not None
        assert (budget.total_usd, budget.daily_usd, budget.since) == (30.0, None, None)
        assert result.out.splitlines()[:2] == [
            "budget set: total $30.00, no daily cap, asks first from $5.00, counting every call",
            "replaces: total $20.00, daily $8.00, asks first from $1.00, "
            "counting calls from 2026-09-01",
        ]
        assert len(rows_of_kind(ledger, "budget")) == 2

    def test_the_first_budget_replaces_nothing(self, command: BudgetCommand) -> None:
        assert "replaces" not in run(command, "set", "--total", "30").out

    def test_a_daily_cap_above_the_total_is_flagged(self, command: BudgetCommand) -> None:
        result = run(command, "set", "--total", "10", "--daily", "10.01")

        assert result.out.splitlines()[1] == (
            "note: the daily cap is above the total cap, so it never limits"
        )

    @pytest.mark.parametrize("daily", ["10", "9.99", "0.01"])
    def test_a_daily_cap_up_to_the_total_is_not(self, command: BudgetCommand, daily: str) -> None:
        assert "note:" not in run(command, "set", "--total", "10", "--daily", daily).out

    def test_money_already_spent_beyond_the_new_total_keeps_the_guard_closed(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *verified(12.0))

        result = run(command, "set", "--total", "10")

        assert result.status == EXIT_OK
        assert result.out.splitlines()[-1] == (
            "guard: every billable call is denied: the total cap of $10.00 is used up"
        )

    def test_a_start_day_leaves_out_what_was_spent_before_it(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *verified(12.0, days_ago=2))

        result = run(command, "set", "--total", "10", "--since", utc_day(NOON - DAY))

        assert result.out.splitlines()[-1].startswith("guard: billable calls go on; up to $10.00")

    def test_a_start_day_counts_what_was_spent_on_that_very_day(
        self, command: BudgetCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *verified(4.0, days_ago=1))

        result = run(command, "set", "--total", "10", "--since", utc_day(NOON - DAY))

        assert result.out.splitlines()[-1].startswith("guard: billable calls go on; up to $6.00")


class TestOnTheCommandLine:
    def test_main_sets_the_budget(
        self, command: BudgetCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main(["budget", "set", "--total", "12"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("budget set: total $12.00")

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["budget"], "the following arguments are required"),
            (["budget", "set"], "--total"),
            (["budget", "set", "--total", "0"], "is not an amount in dollars above 0"),
            (["budget", "set", "--total", "-5"], "is not an amount in dollars above 0"),
            (["budget", "set", "--total", "ten"], "is not an amount in dollars above 0"),
            (["budget", "set", "--total", "nan"], "is not an amount in dollars above 0"),
            (["budget", "set", "--total", "5", "--daily", "0"], "above 0"),
            (["budget", "set", "--total", "5", "--confirm-above", "-1"], "0 or more"),
            (["budget", "set", "--total", "5", "--since", "2026-13-01"], "YYYY-MM-DD"),
            (["budget", "set", "--total", "5", "--since", "yesterday"], "YYYY-MM-DD"),
            (["budget", "set", "--total", "5", "extra"], "unrecognized arguments"),
            (["budget", "show", "extra"], "unrecognized arguments"),
            (["budget", "frobnicate"], "invalid choice"),
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser_and_writes_nothing(
        self,
        command: BudgetCommand,
        ledger: Ledger,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err
        assert file_bytes(ledger) == b""

    def test_the_default_command_works_on_the_ledger_of_the_home_folder(
        self, ledger: Ledger
    ) -> None:
        result = run(BudgetCommand(), "set", "--total", "7")

        assert result.status == EXIT_OK
        budget = ledger.snapshot().budget
        assert budget is not None
        assert budget.total_usd == 7.0
