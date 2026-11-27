"""`falkit breaker reset`: closes an open breaker with one row, and refuses everything else."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_ledger_cli_docs import (
    CUT_OFF,
    GARBAGE,
    file_bytes,
    rows_of_kind,
    run,
    strikes,
    tripped_breaker,
)
from fal_ledger_docs import NOON, BrokenLock, FakeClock, PutRaw, PutRows, budget_row, utc_day
from falkit.breaker_cli import BreakerCommand
from falkit.cli import main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.config import BREAKER_STRIKES
from falkit.ledger import Ledger

SECRET = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"


@pytest.fixture
def command(ledger: Ledger) -> BreakerCommand:
    return BreakerCommand(lambda: ledger)


class TestResettingAnOpenBreaker:
    def test_one_row_is_written_and_it_says_what_was_cleared(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        result = run(command, "reset", "--reason", "the key was rotated")

        rows = rows_of_kind(ledger, "breaker")
        assert [(row.text("action"), row.maybe_text("reason")) for row in rows] == [
            ("reset", "the key was rotated")
        ]
        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.splitlines()[0] == "breaker reset: 3 failures in a row are cleared"

    def test_the_ledger_replays_with_the_breaker_closed_and_the_count_at_zero(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        run(command, "reset")

        state = ledger.snapshot()
        assert (state.breaker_tripped, state.breaker_streak) == (False, 0)

    def test_the_reason_may_be_left_out(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        run(command, "reset")

        assert "reason" not in rows_of_kind(ledger, "breaker")[0].fields

    def test_a_longer_run_of_failures_is_cleared_as_a_whole(
        self, command: BreakerCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *strikes(BREAKER_STRIKES + 2))

        result = run(command, "reset")

        assert result.out.startswith("breaker reset: 5 failures in a row are cleared")

    def test_the_reset_is_logged_with_the_number_of_failures_it_cleared(
        self, command: BreakerCommand, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(*tripped_breaker())

        with caplog.at_level(logging.INFO, logger="falkit.breaker_cli"):
            run(command, "reset")

        assert "breaker reset after 3 failures in a row" in caplog.text

    def test_it_says_that_billable_calls_go_on_when_a_budget_is_set(
        self, command: BreakerCommand, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker(total=50.0))

        result = run(command, "reset")

        assert result.out.splitlines()[-1].startswith(
            "guard: billable calls go on; up to $50.00 can still be reserved"
        )

    def test_it_says_that_calls_stay_denied_when_no_budget_is_set(
        self, command: BreakerCommand, put_rows: PutRows
    ) -> None:
        put_rows(*strikes(BREAKER_STRIKES))

        result = run(command, "reset")

        assert result.status == EXIT_OK
        assert (
            result.out.splitlines()[-1] == "guard: every billable call is denied: no budget is set"
        )


class TestRefusingWhenThereIsNothingToReset:
    @pytest.mark.parametrize("failures", range(BREAKER_STRIKES))
    def test_a_breaker_short_of_the_strikes_is_refused_and_nothing_is_written(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows, failures: int
    ) -> None:
        put_rows(budget_row(50.0), *strikes(failures))
        before = file_bytes(ledger)

        result = run(command, "reset")

        assert result.status == EXIT_REFUSED
        assert result.out == ""
        assert result.err == (
            f"falkit: the breaker is closed ({failures} of {BREAKER_STRIKES} failures in a row), "
            "so there is nothing to reset\n"
        )
        assert file_bytes(ledger) == before

    def test_a_ledger_that_does_not_exist_yet_is_not_created_by_a_refusal(
        self, command: BreakerCommand, ledger: Ledger
    ) -> None:
        result = run(command, "reset")

        assert result.status == EXIT_REFUSED
        assert file_bytes(ledger) == b""

    def test_a_second_reset_is_refused_because_the_first_closed_the_breaker(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        first, second = run(command, "reset"), run(command, "reset")

        assert (first.status, second.status) == (EXIT_OK, EXIT_REFUSED)
        assert len(rows_of_kind(ledger, "breaker")) == 1

    def test_a_refusal_is_logged_with_its_reason(
        self, command: BreakerCommand, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="falkit.ledger_cli_write"):
            run(command, "reset")

        assert "nothing to reset" in caplog.text


class TestADamagedLedger:
    def test_a_damaged_line_stops_the_reset_and_the_file_is_left_alone(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        rows = tripped_breaker()
        put_rows(*rows)
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = run(command, "reset")

        assert result.status == EXIT_REFUSED
        assert f"the ledger has 1 damaged line(s) (line {len(rows) + 1}), so nothing" in result.err
        assert "falkit never repairs the ledger" in result.err
        assert "falkit doctor" in result.err
        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_does_not_stop_it_and_is_closed_before_the_new_row(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(*tripped_breaker())
        put_raw(CUT_OFF)

        result = run(command, "reset")

        assert result.status == EXIT_OK
        state = ledger.snapshot()
        assert (state.breaker_tripped, state.damaged) == (False, [])
        assert [row.text("topic") for row in rows_of_kind(ledger, "note")] == ["torn_tail"]


class TestWhenTheLedgerCannotBeUsed:
    def test_a_lock_nobody_can_take_is_an_error_not_a_refusal(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        locked_out = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)

        result = run(BreakerCommand(lambda: locked_out), "reset")

        assert result.status == EXIT_FAILED
        assert "held by another process" in result.err


class TestWhatIsKeptAndShown:
    def test_a_key_in_the_reason_reaches_neither_the_ledger_nor_the_screen(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        result = run(command, "reset", "--reason", f"swapped key {SECRET}")

        assert result.status == EXIT_OK
        shown = result.out + result.err + file_bytes(ledger).decode()
        assert "abcdef0123456789" not in shown
        assert "swapped key ***" in shown

    def test_an_address_in_the_reason_loses_its_query(
        self, command: BreakerCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(*tripped_breaker())

        run(
            command, "reset", "--reason", "see https://queue.fal.run/a/requests/1?token=TOPSECRET99"
        )

        assert "TOPSECRET99" not in file_bytes(ledger).decode()


class TestOnTheCommandLine:
    def test_main_runs_it_and_returns_its_status(
        self, command: BreakerCommand, put_rows: PutRows, capsys: pytest.CaptureFixture[str]
    ) -> None:
        put_rows(*tripped_breaker())

        status = main(["breaker", "reset"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("breaker reset: 3 failures in a row")

    @pytest.mark.parametrize(
        "argv",
        [
            ["breaker"],
            ["breaker", "open"],
            ["breaker", "reset", "--reason"],
            ["breaker", "reset", "x"],
        ],
        ids=["no action", "unknown action", "reason without words", "stray word"],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser(
        self, command: BreakerCommand, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert "error: " in capsys.readouterr().err

    def test_an_empty_reason_is_refused_by_the_parser(
        self, command: BreakerCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            main(["breaker", "reset", "--reason", "  "], commands=(command,))

        assert "the text needs words" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("argv", "words"),
        [
            (["breaker", "--help"], "once the sign-in and the account are known to be fine"),
            (["breaker", "reset", "--help"], "kinds that point at the sign-in or the account"),
        ],
        ids=["list of actions", "the action"],
    )
    def test_the_help_names_the_sign_in_and_the_account(
        self,
        command: BreakerCommand,
        argv: list[str],
        words: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_OK
        assert words in " ".join(capsys.readouterr().out.split())

    def test_the_default_command_works_on_the_ledger_of_the_home_folder(
        self, put_rows: PutRows, ledger: Ledger
    ) -> None:
        put_rows(*tripped_breaker())

        result = run(BreakerCommand(), "reset")

        assert result.status == EXIT_OK
        assert ledger.snapshot().breaker_tripped is False
        assert NOON > 0
