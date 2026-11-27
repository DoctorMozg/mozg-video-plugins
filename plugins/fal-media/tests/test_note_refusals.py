"""`falkit note` refuses what is no fal address, what the ledger holds already, a damaged ledger."""

from __future__ import annotations

import logging

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, file_bytes, rows_of_kind, run
from fal_ledger_docs import NOON, PutRaw, PutRows, budget_row, event
from fal_note_docs import FILE, OTHER_FILE, SECRET, a_call
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger
from falkit.note_cli import NoteCommand


@pytest.fixture
def command(ledger: Ledger) -> NoteCommand:
    return NoteCommand(lambda: ledger)


class TestRefusingWhatIsNotAFalAddress:
    @pytest.mark.parametrize(
        ("address", "reason"),
        [
            ("https://evil.example/clip.mp4", "is not one of fal's download hosts"),
            ("http://v3.fal.media/files/a/clip.mp4", "only https is allowed"),
            ("https://user:pw@v3.fal.media/files/a/clip.mp4", "it carries credentials"),
            ("https://v3.fal.media:8443/files/a/clip.mp4", "port 8443 is not the https port"),
            ("https://v3.fal.media/files/../clip.mp4", "dot segment"),
            ("file:///etc/passwd", "only https is allowed"),
            ("not a url", "blank"),
            ("", "must be a non-empty text"),
        ],
    )
    def test_the_address_is_checked_the_way_a_download_is_and_nothing_is_written(
        self,
        command: NoteCommand,
        ledger: Ledger,
        put_rows: PutRows,
        address: str,
        reason: str,
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--output", address)

        assert result.status == EXIT_REFUSED
        assert reason in result.err
        assert result.out == ""
        assert file_bytes(ledger) == before

    def test_one_bad_address_among_good_ones_stops_them_all(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--output", FILE, "--output", "https://evil.example/x.mp4")

        assert result.status == EXIT_REFUSED
        assert file_bytes(ledger) == before

    def test_the_refusal_shows_the_address_without_its_query(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed"))

        result = run(command, "toolu_1", "--output", f"https://evil.example/x.mp4?token={SECRET}")

        assert "https://evil.example/x.mp4 is refused" in result.err
        assert "abcdef0123456789" not in result.err


class TestRefusingWhatTheLedgerHoldsAlready:
    def test_a_different_request_id_cannot_replace_the_one_the_call_has(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("pending"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--request-id", "req-other")

        assert result.status == EXIT_REFUSED
        assert result.err == (
            "falkit: toolu_1 already has the request id req-toolu_1, and a note cannot change it\n"
        )
        assert file_bytes(ledger) == before

    def test_the_request_id_of_another_call_is_refused(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("pending", "toolu_2"), *a_call("orphaned", "toolu_1"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--request-id", "req-toolu_2")

        assert result.status == EXIT_REFUSED
        assert result.err == "falkit: the request id req-toolu_2 belongs to the call toolu_2\n"
        assert file_bytes(ledger) == before

    def test_the_request_id_the_call_has_already_is_nothing_to_record(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("pending"))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--request-id", "req-toolu_1")

        assert result.status == EXIT_REFUSED
        assert result.err == ("falkit: nothing to record for toolu_1: the ledger has it already\n")
        assert file_bytes(ledger) == before

    def test_the_same_request_id_with_a_new_address_records_only_the_address(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("pending"))

        result = run(command, "toolu_1", "--request-id", "req-toolu_1", "--output", FILE)

        assert result.status == EXIT_OK
        assert "request_id" not in rows_of_kind(ledger, "note")[0].fields

    def test_addresses_the_call_has_are_not_replaced(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("completed", url=FILE))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--output", OTHER_FILE)

        assert result.status == EXIT_REFUSED
        assert "already has output addresses, kept from its first completion" in result.err
        assert file_bytes(ledger) == before

    @pytest.mark.parametrize("state", ["fetched", "verified"])
    def test_a_call_whose_files_are_recorded_is_left_alone(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state))
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--text", "late remark")

        assert result.status == EXIT_REFUSED
        assert result.err == f"falkit: toolu_1 is {state}: its files are recorded already\n"
        assert file_bytes(ledger) == before

    def test_an_unknown_call_is_refused(self, command: NoteCommand, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_9", "--request-id", "req-abc")

        assert result.status == EXIT_REFUSED
        assert result.err == "falkit: the ledger has no call with the id 'toolu_9'\n"


class TestAReleasedCall:
    def test_it_is_told_that_the_call_still_counts_for_nothing(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("released"))

        result = run(command, "toolu_1", "--output", FILE)

        assert result.out.splitlines()[-2] == (
            "it still counts for $0.00 because it was released; if it ran, set what it cost: "
            "falkit settle toolu_1 --usd X"
        )

    @pytest.mark.parametrize("state", ["orphaned", "pending", "completed", "failed"])
    def test_no_other_call_is_told_so(
        self, command: NoteCommand, put_rows: PutRows, state: str
    ) -> None:
        put_rows(budget_row(50.0), *a_call(state))

        assert "because it was released" not in run(command, "toolu_1", "--text", "x").out

    def test_a_release_at_a_session_end_is_taken_back_so_it_is_not_told_so(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        freed = event(
            "released",
            NOON - 300,
            tool_use_id="toolu_1",
            reason="at session end",
            at_session_end=True,
        )
        put_rows(budget_row(50.0), *a_call("reserved"), freed)

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert "toolu_1 is now pending (it was released)" in result.out
        assert "because it was released" not in result.out

    def test_a_release_settled_at_a_figure_is_not_told_that_it_counts_for_nothing(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        settled = event("settled", NOON - 300, tool_use_id="toolu_1", usd=1.2)
        put_rows(budget_row(50.0), *a_call("released"), settled)

        assert "because it was released" not in run(command, "toolu_1", "--text", "x").out


class TestTheGuardAndTheLog:
    def test_the_output_ends_with_what_the_guard_allows(
        self, command: NoteCommand, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert result.out.splitlines()[-1].startswith("guard: billable calls go on; up to $")

    def test_the_note_is_logged(
        self, command: NoteCommand, put_rows: PutRows, caplog: pytest.LogCaptureFixture
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))

        with caplog.at_level(logging.INFO, logger="falkit.note_cli"):
            run(command, "toolu_1", "--request-id", "req-abc", "--output", FILE)

        assert "noted by hand for toolu_1: request id req-abc, 1 address(es)" in caplog.text


class TestADamagedLedger:
    def test_a_damaged_line_stops_the_note_and_the_file_is_left_alone(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))
        put_raw(GARBAGE)
        before = file_bytes(ledger)

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert result.status == EXIT_REFUSED
        assert "nothing was written" in result.err
        assert file_bytes(ledger) == before

    def test_a_cut_off_last_row_does_not_stop_it(
        self, command: NoteCommand, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0), *a_call("orphaned"))
        put_raw(CUT_OFF)

        result = run(command, "toolu_1", "--request-id", "req-abc")

        assert result.status == EXIT_OK
        assert ledger.snapshot().entries["toolu_1"].request_id == "req-abc"
