"""`falkit orphans --release` and `--billed`: a person decides what became of an orphan."""

from __future__ import annotations

import logging

import pytest
from fal_ledger_cli_docs import file_bytes, rows_of_kind, run
from fal_ledger_docs import ENDPOINT, NOON, PutRows, budget_row, reserved
from fal_orphans_docs import an_orphan
from fal_plan_docs import demo_marker
from falkit.command import EXIT_OK, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_money import known_charge
from falkit.orphans_cli import OrphansCommand
from falkit.request_hash import input_sha256


@pytest.fixture
def command(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


class TestReleasing:
    def test_the_row_frees_the_money_and_the_output_says_so(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        result = run(command, "--release", "toolu_1", "--reason", "not in the dashboard")

        assert (result.status, result.err) == (EXIT_OK, "")
        assert [
            (row.text("tool_use_id"), row.text("reason"))
            for row in rows_of_kind(ledger, "released")
        ] == [("toolu_1", "not in the dashboard")]
        assert result.out.splitlines()[:2] == [
            f"released toolu_1 ({ENDPOINT}): the $2.00 it held is free and it counts for $0.00",
            "an identical call is no longer refused as a duplicate of it",
        ]

    def test_the_guard_line_shows_the_money_that_came_back(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        result = run(command, "--release", "toolu_1", "--reason", "x")

        assert result.out.splitlines()[-1].startswith(
            "guard: billable calls go on; up to $5.00 can still be reserved"
        )

    def test_the_call_counts_for_nothing_and_the_same_input_may_be_sent_again(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())
        sha = input_sha256({"prompt": "toolu_1", "end_user_id": demo_marker("shot", 1)})
        assert ledger.snapshot().duplicate_of(ENDPOINT, sha) is not None

        run(command, "--release", "toolu_1", "--reason", "x")

        state = ledger.snapshot()
        assert (state.duplicate_of(ENDPOINT, sha), known_charge(state.entries["toolu_1"])) == (
            None,
            0.0,
        )

    def test_a_reservation_past_the_limit_that_no_hook_marked_can_be_released(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), reserved("toolu_1", NOON - 900, usd_reserved=2.0))

        result = run(command, "--release", "toolu_1", "--reason", "x")

        assert result.status == EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].state == "released"

    def test_the_release_is_logged_with_the_reason(
        self, command: OrphansCommand, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        with caplog.at_level(logging.INFO, logger="falkit.orphans_cli"):
            run(command, "--release", "toolu_1", "--reason", "not in the dashboard")

        assert f"released orphan toolu_1 ({ENDPOINT}): not in the dashboard" in caplog.text

    def test_a_reason_is_needed_and_nothing_is_written_without_it(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())
        before = file_bytes(ledger)

        result = run(command, "--release", "toolu_1")

        assert result.status == EXIT_USAGE
        assert result.err == (
            "falkit: --release needs --reason: say why the call is believed not to have run\n"
        )
        assert file_bytes(ledger) == before


class TestConfirmingBilled:
    def test_the_worst_case_becomes_the_firm_charge_and_the_call_stays_an_orphan(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        result = run(command, "--billed", "toolu_1")

        assert (result.status, result.err) == (EXIT_OK, "")
        settled = rows_of_kind(ledger, "settled")
        assert [
            (row.text("tool_use_id"), row.number("usd"), row.text("reason")) for row in settled
        ] == [("toolu_1", 2.0, "confirmed billed (orphan)")]
        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, known_charge(entry)) == ("orphaned", 2.0)

    def test_the_output_says_what_changed_and_what_to_do_next(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        lines = run(command, "--billed", "toolu_1").out.splitlines()

        assert lines[:3] == [
            f"confirmed toolu_1 ({ENDPOINT}) as billed: its charge is set at $2.00, "
            "the worst case it held",
            "for the exact figure from the dashboard: falkit settle toolu_1 --usd X",
            "an identical call now asks first, as for a finished take; to fetch what was paid "
            "for, record where it is: falkit note toolu_1 --output URL",
        ]

    def test_the_guard_line_still_counts_the_money(
        self, command: OrphansCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        result = run(command, "--billed", "toolu_1")

        assert result.out.splitlines()[-1].startswith("guard: billable calls go on; up to $3.00")

    def test_the_reason_given_is_kept_after_the_fixed_words(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        run(command, "--billed", "toolu_1", "--reason", "seen on the dashboard at 12:01")

        assert rows_of_kind(ledger, "settled")[0].text("reason") == (
            "confirmed billed (orphan): seen on the dashboard at 12:01"
        )

    def test_a_reservation_past_the_limit_that_no_hook_marked_can_be_confirmed(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(5.0), reserved("toolu_1", NOON - 900, usd_reserved=2.0))

        assert run(command, "--billed", "toolu_1").status == EXIT_OK
        assert known_charge(ledger.snapshot().entries["toolu_1"]) == 2.0

    def test_the_confirmation_is_logged(
        self, command: OrphansCommand, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row(5.0), *an_orphan())

        with caplog.at_level(logging.INFO, logger="falkit.orphans_cli"):
            run(command, "--billed", "toolu_1")

        assert f"confirmed orphan toolu_1 ({ENDPOINT}) as billed" in caplog.text
