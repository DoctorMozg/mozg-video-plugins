"""`falkit settle`: the figure a person read off the dashboard becomes the charge of one call."""

from __future__ import annotations

import logging

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, file_bytes, rows_of_kind, run
from fal_ledger_docs import ENDPOINT, NOON, SHA, PutRaw, PutRows, budget_row, event, reserved
from fal_plan_docs import CALL_STATES, Call
from falkit.cli import main
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.ledger import Ledger
from falkit.ledger_money import charge_of, known_charge
from falkit.settle_cli import SettleCommand

SECRET = "11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789"
IN_FLIGHT = ("reserved", "pending", "orphaned")


def a_call(state: str = "verified", tool_use_id: str = "toolu_1") -> Call:
    return Call(tool_use_id, ENDPOINT, {"prompt": tool_use_id}, state=state, reserved_usd=2.0)


@pytest.fixture
def command(ledger: Ledger) -> SettleCommand:
    return SettleCommand(lambda: ledger)


class TestSettlingACallInAnyState:
    @pytest.mark.parametrize("state", CALL_STATES)
    def test_one_row_is_written_and_the_figure_becomes_the_charge(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state).rows())

        result = run(command, "toolu_1", "--usd", "0.55", "--reason", "dashboard 25 Oct")

        rows = rows_of_kind(ledger, "settled")
        assert [(row.text("tool_use_id"), row.number("usd")) for row in rows] == [("toolu_1", 0.55)]
        assert (result.status, result.err) == (EXIT_OK, "")
        entry = ledger.snapshot().entries["toolu_1"]
        assert (entry.state, known_charge(entry), charge_of(entry)) == (state, 0.55, 0.55)

    @pytest.mark.parametrize(
        ("state", "counted", "basis"),
        [
            ("reserved", "$2.00", "a worst case"),
            ("pending", "$2.00", "a worst case"),
            ("completed", "$2.00", "a worst case"),
            ("fetched", "$2.00", "a worst case"),
            ("verified", "$1.00", "a firm charge"),
            ("cancelled", "$2.00", "a worst case"),
            ("orphaned", "$2.00", "a worst case"),
            ("released", "$0.00", "a firm charge"),
            ("failed", "$0.00", "a firm charge"),
            ("refused", "$2.00", "a worst case"),
        ],
    )
    def test_the_first_line_names_the_call_and_what_it_was_counted_at(
        self, command: SettleCommand, put_rows: PutRows, state: str, counted: str, basis: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state).rows())

        result = run(command, "toolu_1", "--usd", "0.55")

        assert result.out.splitlines()[0] == (
            f"settled toolu_1 ({ENDPOINT}) at $0.55; it was counted at {counted} as {basis}, "
            f"state {state}"
        )

    def test_a_hold_freed_at_session_end_is_said_to_have_been_a_guess_not_a_firm_charge(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        freed = event(
            "released",
            NOON - 300,
            tool_use_id="toolu_1",
            reason="at session end",
            at_session_end=True,
        )
        put_rows(budget_row(50.0), *a_call("reserved").rows(), freed)

        result = run(command, "toolu_1", "--usd", "0.55")

        assert result.out.splitlines()[0] == (
            f"settled toolu_1 ({ENDPOINT}) at $0.55; it was counted at $0.00 as a guess made "
            "when its session ended, state released"
        )

    def test_the_same_hold_settled_twice_is_firm_the_second_time(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        freed = event(
            "released",
            NOON - 300,
            tool_use_id="toolu_1",
            reason="at session end",
            at_session_end=True,
        )
        put_rows(budget_row(50.0), *a_call("reserved").rows(), freed)
        run(command, "toolu_1", "--usd", "0.55")

        result = run(command, "toolu_1", "--usd", "0.60")

        assert "it was counted at $0.55 as a firm charge, state released" in result.out

    def test_a_call_that_was_only_a_reservation_is_counted_at_its_worst_case_before(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("reserved").rows())

        result = run(command, "toolu_1", "--usd", "0.55")

        assert "it was counted at $2.00 as a worst case, state reserved" in result.out

    def test_a_measured_call_is_counted_at_its_measured_charge_before(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("verified").rows())

        result = run(command, "toolu_1", "--usd", "0.55")

        assert "it was counted at $1.00 as a firm charge, state verified" in result.out

    def test_a_call_that_cost_nothing_may_be_settled_at_zero(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned").rows())

        result = run(command, "toolu_1", "--usd", "0")

        assert result.status == EXIT_OK
        assert known_charge(ledger.snapshot().entries["toolu_1"]) == 0.0

    def test_a_second_settlement_replaces_the_first_and_says_it_was_firm(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("verified").rows())
        run(command, "toolu_1", "--usd", "0.55")

        result = run(command, "toolu_1", "--usd", "0.70")

        assert "it was counted at $0.55 as a firm charge" in result.out
        assert known_charge(ledger.snapshot().entries["toolu_1"]) == 0.70
        assert len(rows_of_kind(ledger, "settled")) == 2

    def test_the_settlement_is_logged_with_the_figure_and_what_it_replaced(
        self,
        command: SettleCommand,
        put_rows: PutRows,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        put_rows(budget_row(50.0), *a_call("verified").rows())

        with caplog.at_level(logging.INFO, logger="falkit.settle_cli"):
            run(command, "toolu_1", "--usd", "0.55")

        assert "settled toolu_1 at 0.55, counted at 1.0 before" in caplog.text

    def test_the_reason_is_kept_with_the_figure(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        run(command, "toolu_1", "--usd", "0.55", "--reason", "dashboard, row 3")

        assert ledger.snapshot().entries["toolu_1"].settle_reason == "dashboard, row 3"

    def test_the_reason_may_be_left_out(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        run(command, "toolu_1", "--usd", "0.55")

        assert "reason" not in rows_of_kind(ledger, "settled")[0].fields


class TestHowTheCallIsNamed:
    def test_a_request_id_names_the_call_and_the_row_carries_its_tool_use_id(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed").rows())

        result = run(command, "req-toolu_1", "--usd", "0.55")

        assert result.status == EXIT_OK
        assert rows_of_kind(ledger, "settled")[0].text("tool_use_id") == "toolu_1"

    def test_the_blanks_around_an_id_do_not_matter(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        assert run(command, "  toolu_1 ", "--usd", "0.55").status == EXIT_OK

    def test_only_the_named_call_is_changed(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call(tool_use_id="toolu_1").rows())
        put_rows(*a_call(tool_use_id="toolu_2").rows())

        run(command, "toolu_2", "--usd", "0.55")

        entries = ledger.snapshot().entries
        assert (known_charge(entries["toolu_1"]), known_charge(entries["toolu_2"])) == (1.0, 0.55)

    @pytest.mark.parametrize("call", ["toolu_9", "req-nothing", "TOOLU_1", "toolu"])
    def test_an_unknown_call_is_refused_and_nothing_is_written(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows, call: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())
        before = file_bytes(ledger)

        result = run(command, call, "--usd", "0.55")

        assert result.status == EXIT_REFUSED
        assert result.out == ""
        assert result.err == f"falkit: the ledger has no call with the id '{call}'\n"
        assert file_bytes(ledger) == before


class TestWhatIsSaidAboutTheFigure:
    def test_a_figure_above_the_worst_case_is_flagged(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        result = run(command, "toolu_1", "--usd", "2.01")

        assert "note: $2.01 is above the $2.00 that was reserved" in result.out

    @pytest.mark.parametrize("figure", ["2", "1.99", "0"])
    def test_a_figure_up_to_the_worst_case_is_not(
        self, command: SettleCommand, put_rows: PutRows, figure: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        assert "above the" not in run(command, "toolu_1", "--usd", figure).out

    @pytest.mark.parametrize("state", CALL_STATES)
    def test_a_call_that_is_still_going_is_flagged_and_the_others_are_not(
        self, command: SettleCommand, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state).rows())

        result = run(command, "toolu_1", "--usd", "0.55")

        assert ("is still" in result.out) == (state in IN_FLIGHT)

    def test_it_ends_with_what_the_guard_allows_now(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(10.0), *a_call("verified").rows())

        result = run(command, "toolu_1", "--usd", "4")

        assert result.out.splitlines()[-1].startswith(
            "guard: billable calls go on; up to $6.00 can still be reserved"
        )

    def test_a_settlement_that_brings_the_spend_under_the_cap_opens_the_guard_again(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.0), *a_call("reserved").rows())

        result = run(command, "toolu_1", "--usd", "0.5")

        assert result.out.splitlines()[-1].startswith("guard: billable calls go on; up to $1.50")

    def test_a_settlement_that_uses_up_the_cap_closes_it(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(2.0), *a_call("verified").rows())

        result = run(command, "toolu_1", "--usd", "2")

        assert result.out.splitlines()[-1] == (
            "guard: every billable call is denied: the total cap of $2.00 is used up"
        )

    def test_without_a_budget_the_guard_still_says_it_denies_every_call(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(*a_call().rows())

        result = run(command, "toolu_1", "--usd", "0.5")

        assert result.status == EXIT_OK
        assert (
            result.out.splitlines()[-1] == "guard: every billable call is denied: no budget is set"
        )


class TestADamagedLedger:
    def test_a_damaged_line_stops_the_settlement_and_the_file_is_left_alone(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--usd", "0.55")

        assert result.status == EXIT_REFUSED
        assert "damaged line(s)" in result.err
        assert "nothing was written" in result.err
        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_does_not_stop_it(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())
        put_raw(CUT_OFF)

        result = run(command, "toolu_1", "--usd", "0.55")

        assert result.status == EXIT_OK
        assert known_charge(ledger.snapshot().entries["toolu_1"]) == 0.55


class TestWhatIsKeptAndShown:
    def test_a_key_in_the_reason_reaches_neither_the_ledger_nor_the_screen(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        result = run(command, "toolu_1", "--usd", "0.55", "--reason", f"key {SECRET} on screen")

        shown = result.out + result.err + file_bytes(ledger).decode()
        assert "abcdef0123456789" not in shown
        assert "key ***" in shown

    def test_the_query_of_an_address_in_the_reason_is_not_stored(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        run(
            command,
            "toolu_1",
            "--usd",
            "0.55",
            "--reason",
            "https://fal.media/f/a.mp4?sig=TOPSECRET99",
        )

        assert "TOPSECRET99" not in file_bytes(ledger).decode()

    def test_the_output_never_repeats_the_reason(
        self, command: SettleCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        result = run(command, "toolu_1", "--usd", "0.55", "--reason", "private remark")

        assert "private remark" not in result.out


class TestOnTheCommandLine:
    def test_main_runs_it_and_returns_its_status(
        self, command: SettleCommand, put_rows: PutRows, capsys: pytest.CaptureFixture[str]
    ) -> None:
        put_rows(budget_row(50.0), *a_call().rows())

        status = main(["settle", "toolu_1", "--usd", "0.55"], commands=(command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("settled toolu_1 ")

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["settle"], "the following arguments are required"),
            (["settle", "toolu_1"], "--usd"),
            (["settle", "toolu_1", "--usd"], "expected one argument"),
            (["settle", "toolu_1", "--usd", "-1"], "is not an amount in dollars, 0 or more"),
            (["settle", "toolu_1", "--usd", "nan"], "is not an amount in dollars, 0 or more"),
            (["settle", "toolu_1", "--usd", "five"], "is not an amount in dollars, 0 or more"),
            (["settle", " ", "--usd", "1"], "the call id needs a name"),
            (["settle", "toolu_1", "--usd", "1", "--reason", " "], "the text needs words"),
            (["settle", "toolu_1", "--usd", "1", "extra"], "unrecognized arguments"),
        ],
        ids=[
            "nothing",
            "no figure",
            "figure without value",
            "loss",
            "not a number",
            "a word",
            "blank id",
            "blank reason",
            "stray word",
        ],
    )
    def test_a_line_that_does_not_fit_is_refused_by_the_parser(
        self,
        command: SettleCommand,
        argv: list[str],
        complaint: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            main(argv, commands=(command,))

        assert stopped.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err

    def test_a_refused_line_writes_nothing(
        self, command: SettleCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), reserved("toolu_1", NOON - 5, input_sha256=SHA))
        before = file_bytes(ledger)

        with pytest.raises(SystemExit):
            main(["settle", "toolu_1", "--usd", "-3"], commands=(command,))

        assert file_bytes(ledger) == before
