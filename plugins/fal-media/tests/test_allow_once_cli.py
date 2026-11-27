"""`falkit allow-once`: one note row for a fresh refused question, a refusal for anything else."""

from __future__ import annotations

import pytest
from fal_ledger_cli_docs import rows_of_kind, run
from fal_ledger_docs import ENDPOINT, NOON, SHA, FakeClock, PutRows, budget_row, event
from falkit.allow_once_cli import AllowOnceCommand
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.config import APPROVAL_TTL_SECONDS
from falkit.ledger import Ledger
from falkit.ledger_state import APPROVED_TOPIC, UNHEARD_RULE


@pytest.fixture
def command(ledger: Ledger) -> AllowOnceCommand:
    return AllowOnceCommand(lambda: ledger)


@pytest.fixture
def refused(put_rows: PutRows) -> None:
    """A clip whose question the guard refused to put, a minute before the test clock."""
    put_rows(
        budget_row(),
        event(
            "denied",
            NOON - 60,
            rule=UNHEARD_RULE,
            tool_use_id="toolu_1",
            endpoint=ENDPOINT,
            input_sha256=SHA,
        ),
    )


@pytest.mark.usefixtures("refused")
class TestApproving:
    def test_one_note_is_written_and_the_yes_covers_the_input(
        self, command: AllowOnceCommand, ledger: Ledger
    ) -> None:
        result = run(command, "toolu_1", "--reason", "Approve to a $2.10 clip")

        [row] = rows_of_kind(ledger, "note")
        assert (row.text("topic"), row.text("call"), row.text("text")) == (
            APPROVED_TOPIC,
            "toolu_1",
            "Approve to a $2.10 clip",
        )
        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.startswith(f"approved once: the identical call to {ENDPOINT} may run")
        assert ledger.snapshot().approval_for(ENDPOINT, SHA, NOON) is not None

    def test_a_second_yes_while_the_first_is_unused_is_refused(
        self, command: AllowOnceCommand, ledger: Ledger
    ) -> None:
        run(command, "toolu_1")

        result = run(command, "toolu_1")

        assert result.status == EXIT_REFUSED
        assert "approved already" in result.err
        assert len(rows_of_kind(ledger, "note")) == 1

    def test_a_refusal_older_than_the_time_a_yes_counts_is_refused(
        self, command: AllowOnceCommand, ledger: Ledger, clock: FakeClock
    ) -> None:
        clock.now += APPROVAL_TTL_SECONDS

        result = run(command, "toolu_1")

        assert result.status == EXIT_REFUSED
        assert "send the call again" in result.err
        assert rows_of_kind(ledger, "note") == []


class TestNothingToApprove:
    def test_a_call_that_was_never_refused_for_an_unseen_question_is_refused(
        self, command: AllowOnceCommand, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row())

        result = run(command, "toolu_9")

        assert result.status == EXIT_REFUSED
        assert "no open ask_unheard refusal" in result.err
        assert rows_of_kind(ledger, "note") == []
