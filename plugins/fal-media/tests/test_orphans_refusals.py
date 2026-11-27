"""`falkit orphans`: what it refuses to decide, and what it does with a damaged ledger."""

from __future__ import annotations

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, document_of, file_bytes, rows_of_kind, run
from fal_ledger_docs import NOON, PutRaw, PutRows, budget_row, event
from fal_orphans_docs import LINE, a_call, an_orphan
from fal_plan_docs import CALL_STATES
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger
from falkit.orphans_cli import OrphansCommand
from falkit.settle_cli import SettleCommand


@pytest.fixture
def command(ledger: Ledger) -> OrphansCommand:
    return OrphansCommand(lambda: ledger)


class TestRefusingWhatIsNotAnUndecidedOrphan:
    @pytest.mark.parametrize("option", ["--billed", "--release"])
    @pytest.mark.parametrize("state", [state for state in CALL_STATES if state != "orphaned"])
    def test_a_call_that_is_not_an_orphan_is_refused_and_nothing_is_written(
        self,
        command: OrphansCommand,
        ledger: Ledger,
        put_rows: PutRows,
        state: str,
        option: str,
    ) -> None:
        put_rows(budget_row(50.0), *a_call("toolu_1", state, age=30.0).rows())
        before = file_bytes(ledger)

        result = run(command, option, "toolu_1", "--reason", "x")

        assert result.status == EXIT_REFUSED
        assert result.out == ""
        assert result.err.startswith(f"falkit: toolu_1 is not an orphan: it is {state}, and only")
        assert "use `falkit settle`" in result.err
        assert file_bytes(ledger) == before

    @pytest.mark.parametrize("option", ["--billed", "--release"])
    def test_an_orphan_that_was_already_decided_is_refused_the_way_to_change_it_is_settle(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows, option: str
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        run(command, "--billed", "toolu_1")
        before = file_bytes(ledger)

        result = run(command, option, "toolu_1", "--reason", "x")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            "falkit: toolu_1 is already decided: its charge is set at $2.00. "
            "To change the figure, use `falkit settle`\n"
        )
        assert file_bytes(ledger) == before

    @pytest.mark.parametrize("option", ["--billed", "--release"])
    def test_the_refusal_of_a_decided_orphan_names_the_figure_that_was_set_by_hand(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows, option: str
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        run(SettleCommand(lambda: ledger), "toolu_1", "--usd", "0.5")

        result = run(command, option, "toolu_1", "--reason", "x")

        assert "its charge is set at $0.50." in result.err

    @pytest.mark.parametrize("option", ["--billed", "--release"])
    @pytest.mark.parametrize("call", ["toolu_9", "req-toolu_1"])
    def test_an_unknown_call_is_refused(
        self, command: OrphansCommand, put_rows: PutRows, option: str, call: str
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        result = run(command, option, call, "--reason", "x")

        assert result.status == EXIT_REFUSED
        assert result.err == f"falkit: the ledger has no call with the id '{call}'\n"

    @pytest.mark.parametrize("option", ["--billed", "--release"])
    def test_an_orphan_named_by_its_request_id_is_decided_under_its_own_call(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows, option: str
    ) -> None:
        known = event("status", NOON - 100, request_id="req-77", status="IN_QUEUE")
        put_rows(budget_row(50.0), *an_orphan(), known)

        result = run(command, option, "req-77", "--reason", "x")

        state = ledger.snapshot()
        assert (result.status, state.anomalies) == (EXIT_OK, [])
        assert state.entries["toolu_1"].settled_usd is not None

    def test_a_second_release_is_refused_because_the_first_decided_it(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())

        first = run(command, "--release", "toolu_1", "--reason", "x")
        second = run(command, "--release", "toolu_1", "--reason", "x")

        assert (first.status, second.status) == (EXIT_OK, EXIT_REFUSED)
        assert len(rows_of_kind(ledger, "released")) == 1
        assert "it is released" in second.err

    def test_only_the_named_orphan_is_decided(
        self, command: OrphansCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan("toolu_1"), *an_orphan("toolu_2"))

        run(command, "--release", "toolu_2", "--reason", "x")

        entries = ledger.snapshot().entries
        assert (entries["toolu_1"].state, entries["toolu_2"].state) == ("orphaned", "released")


class TestADamagedLedger:
    def test_the_list_shows_what_can_be_read_and_ends_with_an_error(
        self, command: OrphansCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        rows = [budget_row(50.0), *an_orphan()]
        put_rows(*rows)
        put_raw(GARBAGE)

        result = run(command)

        assert result.status == EXIT_FAILED
        assert result.out.splitlines()[1] == LINE
        assert result.err == (
            f"falkit: the ledger has 1 damaged line(s) (line {len(rows) + 1}), so what is shown "
            "may be incomplete. falkit never repairs the ledger: run `falkit doctor`\n"
        )

    def test_the_json_list_names_the_damaged_line(
        self, command: OrphansCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        rows = [budget_row(50.0), *an_orphan()]
        put_rows(*rows)
        put_raw(GARBAGE)

        result = run(command, "--json")

        damaged = document_of(result)["ledger"]
        assert isinstance(damaged, dict)
        assert [line["line"] for line in damaged["damaged_lines"]] == [len(rows) + 1]
        assert result.status == EXIT_FAILED

    @pytest.mark.parametrize("option", ["--billed", "--release"])
    def test_a_decision_is_refused_and_the_file_is_left_alone(
        self,
        command: OrphansCommand,
        ledger: Ledger,
        put_rows: PutRows,
        put_raw: PutRaw,
        option: str,
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = run(command, option, "toolu_1", "--reason", "x")

        assert result.status == EXIT_REFUSED
        assert "nothing was written" in result.err
        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_is_told_but_is_no_error(
        self, command: OrphansCommand, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0), *an_orphan())
        put_raw(CUT_OFF)

        result = run(command)

        assert result.status == EXIT_OK
        assert "a cut-off last row" in result.err
