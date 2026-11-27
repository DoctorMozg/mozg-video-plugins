"""The one locked write that the money commands share, and the refusals they have in common."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fal_ledger_cli_docs import CUT_OFF, GARBAGE, RecordingLock, file_bytes, rows_of_kind
from fal_ledger_docs import (
    ENDPOINT,
    BrokenLock,
    FakeClock,
    PutRaw,
    PutRows,
    budget_row,
    utc_day,
)
from fal_plan_docs import Call
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.ledger import Ledger, LedgerSession
from falkit.ledger_cli_write import Mutation, Refusal, require_call, require_intact, write_row
from falkit.ledger_file import LedgerStorageError
from falkit.ledger_state import LedgerState

CALL = Call("toolu_1", ENDPOINT, {"prompt": "one"}, state="completed")


def noting(session: LedgerSession) -> tuple[str, ...]:
    session.append("note", topic="written_by_test")
    return ("a note was added",)


def refusing(session: LedgerSession) -> tuple[str, ...]:
    raise Refusal("the test says no")


def breaking(session: LedgerSession) -> tuple[str, ...]:
    raise LedgerStorageError("the disk is full")


def write(ledger: Ledger, mutation: Mutation) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = write_row(ledger, mutation, out, err)
    return status, out.getvalue(), err.getvalue()


class TestWritingOneRow:
    def test_the_lines_of_the_mutation_come_first_and_the_guard_last(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))

        status, out, err = write(ledger, noting)

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == "a note was added"
        assert out.splitlines()[-1].startswith("guard: billable calls go on; up to $50.00")
        assert len(out.splitlines()) == 2

    def test_the_row_is_in_the_file_after_the_call(self, ledger: Ledger, put_rows: PutRows) -> None:
        put_rows(budget_row(50.0))

        write(ledger, noting)

        assert [row.text("topic") for row in rows_of_kind(ledger, "note")] == ["written_by_test"]

    def test_the_guard_line_is_told_from_the_state_after_the_row(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0), *CALL.rows())

        def spending(session: LedgerSession) -> tuple[str, ...]:
            session.append("settled", tool_use_id="toolu_1", usd=45.0)
            return ()

        _, out, _ = write(ledger, spending)

        assert out.splitlines() == [
            "guard: billable calls go on; up to $5.00 can still be reserved, "
            "and a call of $5.00 or more, or over half of what is left, asks first"
        ]

    def test_the_mutation_runs_while_the_lock_is_held_and_nothing_is_left_held(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        lock = RecordingLock()
        ledger = Ledger(fal_home, clock=clock, lock=lock, day_of=utc_day)

        def watching(session: LedgerSession) -> tuple[str, ...]:
            lock.diary.append("mutation")
            return ()

        write(ledger, watching)

        assert lock.diary == ["taken", "mutation", "given back"]

    def test_a_ledger_without_a_file_gets_one_when_a_row_is_written(self, ledger: Ledger) -> None:
        assert not ledger.path.exists()

        write(ledger, noting)

        assert ledger.path.exists()


class TestRefusing:
    def test_a_refusal_ends_with_the_refused_status_and_the_reason_on_stderr(
        self, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0))
        before = file_bytes(ledger)

        status, out, err = write(ledger, refusing)

        assert (status, out, err) == (EXIT_REFUSED, "", "falkit: the test says no\n")
        assert file_bytes(ledger) == before

    def test_the_lock_is_given_back_after_a_refusal(self, fal_home: Path, clock: FakeClock) -> None:
        lock = RecordingLock()

        write(Ledger(fal_home, clock=clock, lock=lock, day_of=utc_day), refusing)

        assert lock.diary == ["taken", "given back"]

    def test_a_failure_of_the_storage_is_not_taken_for_a_refusal(self, ledger: Ledger) -> None:
        with pytest.raises(LedgerStorageError, match="the disk is full"):
            write(ledger, breaking)

    def test_a_lock_that_cannot_be_taken_is_not_taken_for_a_refusal(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        locked_out = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)

        with pytest.raises(LedgerStorageError, match="held by another process"):
            write(locked_out, noting)

    def test_a_damaged_line_stops_the_write_before_the_mutation_runs(
        self, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0))
        put_raw(GARBAGE)
        before = file_bytes(ledger)
        ran: list[str] = []

        def watching(session: LedgerSession) -> tuple[str, ...]:
            ran.append("ran")
            return ()

        status, _, err = write(ledger, watching)

        assert (status, ran, file_bytes(ledger)) == (EXIT_REFUSED, [], before)
        assert "the ledger has 1 damaged line(s) (line 2), so nothing was written" in err

    def test_a_cut_off_last_row_does_not(
        self, ledger: Ledger, put_rows: PutRows, put_raw: PutRaw
    ) -> None:
        put_rows(budget_row(50.0))
        put_raw(CUT_OFF)

        status, _, _ = write(ledger, noting)

        assert status == EXIT_OK


class TestTheChecksTheyShare:
    def test_an_intact_state_passes(self) -> None:
        require_intact(LedgerState.replay(b""))

    def test_a_cut_off_row_alone_passes(self) -> None:
        require_intact(LedgerState.replay(CUT_OFF))

    def test_a_damaged_line_is_refused_with_the_way_on(self) -> None:
        with pytest.raises(Refusal) as refused:
            require_intact(LedgerState.replay(GARBAGE))

        assert str(refused.value) == (
            "the ledger has 1 damaged line(s) (line 1), so nothing was written. "
            "falkit never repairs the ledger, and the guard denies billable calls until it is "
            "checked: run `falkit doctor`"
        )

    @pytest.mark.parametrize("call", ["toolu_1", "req-toolu_1"])
    def test_a_call_is_found_by_either_of_its_ids(
        self, ledger: Ledger, put_rows: PutRows, call: str
    ) -> None:
        put_rows(*CALL.rows())

        assert require_call(ledger.snapshot(), call).tool_use_id == "toolu_1"

    @pytest.mark.parametrize("call", ["", "toolu_2", "req-toolu_2", " toolu_1"])
    def test_an_id_that_names_no_call_is_refused_and_quoted(
        self, ledger: Ledger, put_rows: PutRows, call: str
    ) -> None:
        put_rows(*CALL.rows())

        with pytest.raises(Refusal) as refused:
            require_call(ledger.snapshot(), call)

        assert str(refused.value) == f"the ledger has no call with the id '{call}'"
