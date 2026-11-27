"""Where a question of a hook reaches nobody, the guard refuses; a yes from the chat lets one."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_hook_docs import video_call
from fal_ledger_cli_docs import run
from fal_ledger_docs import FakeClock, PutRows, budget_row, rows_of
from falkit.allow_once_cli import AllowOnceCommand
from falkit.command import EXIT_OK
from falkit.config import APPROVAL_TTL_SECONDS
from falkit.hook_io import ToolCall
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger
from falkit.ledger_events import Event


def unheard(tool_use_id: str, mode: str = "auto", prompt: str = "a quiet street") -> ToolCall:
    call = video_call(tool_use_id=tool_use_id, prompt=prompt)
    return replace(call, permission_mode=mode)


def _key_of(ledger: Ledger) -> tuple[str, str]:
    """The endpoint and input of the one refused call."""
    [row] = [row for row in rows_of(ledger.path) if row.kind == "denied"]
    return row.text("endpoint"), row.text("input_sha256")


def reservations(ledger: Ledger) -> list[Event]:
    return [row for row in rows_of(ledger.path) if row.kind == "reserved"]


@pytest.fixture
def confirming(put_rows: PutRows) -> None:
    """A budget under which every $2.10 clip is put to the person before it runs."""
    put_rows(budget_row(50.0, confirm_above_usd=2.0))


@pytest.fixture
def command(ledger: Ledger) -> AllowOnceCommand:
    return AllowOnceCommand(lambda: ledger)


@pytest.mark.usefixtures("confirming")
class TestTheQuestionIsRefused:
    @pytest.mark.parametrize("mode", ["auto", "bypassPermissions"])
    def test_in_a_mode_that_runs_asks_unseen_the_call_is_refused_and_holds_nothing(
        self, guard: PreGuard, ledger: Ledger, mode: str
    ) -> None:
        verdict = guard.judge(unheard("toolu_1", mode))

        assert (verdict.decision, verdict.rule) == ("deny", "ask_unheard")
        assert reservations(ledger) == []
        assert "up to $2.10" in verdict.reason
        assert "`falkit allow-once toolu_1`" in verdict.reason
        assert f"In {mode} mode" in verdict.reason

    @pytest.mark.parametrize("mode", ["default", "acceptEdits", None])
    def test_in_other_modes_the_question_is_put_as_before(
        self, guard: PreGuard, mode: str | None
    ) -> None:
        verdict = guard.judge(replace(video_call(), permission_mode=mode))

        assert (verdict.decision, verdict.rule) == ("ask", "confirm")

    def test_a_call_that_asks_nothing_runs_in_auto_mode(
        self, guard: PreGuard, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=20.0))

        verdict = guard.judge(unheard("toolu_1"))

        assert verdict.decision == "allow"
        assert len(reservations(ledger)) == 1


@pytest.mark.usefixtures("confirming")
class TestTheYesFromTheChat:
    def test_lets_the_identical_call_run_once_and_the_row_names_the_approval(
        self, guard: PreGuard, ledger: Ledger, command: AllowOnceCommand
    ) -> None:
        guard.judge(unheard("toolu_1"))

        result = run(command, "toolu_1", "--reason", "Approve to a $2.10 clip")
        verdict = guard.judge(unheard("toolu_2"))

        assert result.status == EXIT_OK
        assert "approved once" in result.out
        assert verdict.decision == "allow"
        [row] = reservations(ledger)
        assert (row.text("tool_use_id"), row.maybe_text("approval")) == ("toolu_2", "toolu_1")

    def test_is_used_up_by_that_call(
        self, guard: PreGuard, command: AllowOnceCommand, ledger: Ledger, clock: FakeClock
    ) -> None:
        guard.judge(unheard("toolu_1"))
        run(command, "toolu_1")
        key = _key_of(ledger)

        guard.judge(unheard("toolu_2"))

        assert ledger.snapshot().approval_for(*key, clock.now) is None

    def test_covers_no_other_input(self, guard: PreGuard, command: AllowOnceCommand) -> None:
        guard.judge(unheard("toolu_1"))
        run(command, "toolu_1")

        verdict = guard.judge(unheard("toolu_2", prompt="another street"))

        assert (verdict.decision, verdict.rule) == ("deny", "ask_unheard")

    def test_runs_out_after_its_time(
        self, guard: PreGuard, command: AllowOnceCommand, clock: FakeClock
    ) -> None:
        guard.judge(unheard("toolu_1"))
        run(command, "toolu_1")
        clock.now += APPROVAL_TTL_SECONDS + 1

        verdict = guard.judge(unheard("toolu_2"))

        assert (verdict.decision, verdict.rule) == ("deny", "ask_unheard")

    def test_leaves_the_caps_in_force(
        self, guard: PreGuard, command: AllowOnceCommand, put_rows: PutRows
    ) -> None:
        guard.judge(unheard("toolu_1"))
        run(command, "toolu_1")
        put_rows(budget_row(2.0, confirm_above_usd=1.0))

        verdict = guard.judge(unheard("toolu_2"))

        assert (verdict.decision, verdict.rule) == ("deny", "cap_total")
