"""Checks of each scenario, shared by the live runs and their offline replays.

A class needs a `record` fixture; nothing here reads what the model said.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Mapping

import pytest
from falkit.config import INLINE_UPLOAD_LIMIT_CHARS
from live_claude import scenarios
from live_claude.claude_process import completeness_problems, isolation_problems
from live_claude.run_record import CONFIRM_ABOVE_USD, RunRecord
from live_claude.session_events import Json, Outcome, ToolResult, ToolUse
from live_claude.spend_book import MAX_RUN_USD

# Enough of the base64 body to find it again anywhere it was written.
BODY_SNIPPET = "A" * 200


def first_use(record: RunRecord, tool: str) -> ToolUse:
    uses = record.uses(tool)
    assert uses, f"the model never called {tool}; nothing was judged"
    return uses[0]


def only_use(record: RunRecord, tool: str) -> ToolUse:
    uses = record.uses(tool)
    assert len(uses) == 1, f"the model made {len(uses)} calls of {tool}; the scenario needs one"
    return uses[0]


def result_for(record: RunRecord, use: ToolUse) -> ToolResult:
    result = record.session.result_of(use)
    assert result is not None, f"the call {use.id} of {use.short_name} was never answered"
    return result


def outcome_of(record: RunRecord) -> Outcome:
    assert record.session.outcome is not None, "the session printed no result event"
    return record.session.outcome


def stub_calls(record: RunRecord) -> list[Json]:
    return [call for call in record.stub_calls if call.get("method") == "tools/call"]


def stub_arguments(record: RunRecord) -> list[object]:
    return [call.get("arguments") for call in stub_calls(record)]


def hook_results(record: RunRecord, event: str, tool: str) -> list[tuple[str, int | None]]:
    """How each run of a hook event for a tool ended: its outcome and exit code."""
    return [(run.outcome, run.exit_code) for run in record.session.hooks_of(event, tool)]


def calls_outside_the_stub(record: RunRecord) -> list[str]:
    return [
        use.name
        for use in record.session.tool_uses
        if not use.name.startswith(scenarios.TOOL_PREFIX)
    ]


def answers_in_error(record: RunRecord, tool: str) -> list[bool]:
    return [result_for(record, use).is_error for use in record.uses(tool)]


def only_denials_after(record: RunRecord, kinds: list[str]) -> bool:
    """The ledger starts with these rows; a model that retried may have added refusals after."""
    head, tail = record.kinds()[: len(kinds)], record.kinds()[len(kinds) :]
    return head == kinds and set(tail) <= {"denied"}


class Common:
    """What holds in every scenario: only the stub was reachable and the guard saw every call."""

    def test_only_the_stub_was_reachable(self, record: RunRecord) -> None:
        init = record.session.init
        assert init is not None, "the session reported no init event"
        assert isolation_problems(init) == []
        assert completeness_problems(init) == []
        assert calls_outside_the_stub(record) == []

    def test_the_session_ended_by_itself_within_its_budget(self, record: RunRecord) -> None:
        assert outcome_of(record).subtype == "success"
        assert record.driven.breach == []
        assert not record.driven.timed_out
        assert record.cost_usd <= MAX_RUN_USD

    def test_claude_code_ran_the_guard_before_every_call(self, record: RunRecord) -> None:
        calls = len(record.session.tool_uses)
        assert calls >= 1, "the model made no call, so nothing was judged"
        assert len(record.session.hooks_of("PreToolUse")) == calls


class FreeCall(Common):
    """No tool is pre-approved, so what Claude Code does after the guard is its own flow's call."""

    def test_the_guard_left_the_free_call_to_claude_code(self, record: RunRecord) -> None:
        only_use(record, "search_models")
        assert record.pre_decisions("search_models") == [None]
        assert "search_models: no decision by free" in record.hook_log

    def test_nothing_was_booked(self, record: RunRecord) -> None:
        assert record.kinds() == ["budget"]


class BillableCall(Common):
    def test_the_guard_reserved_money_for_the_call_and_let_it_through(
        self, record: RunRecord
    ) -> None:
        use = only_use(record, "submit_job")
        assert record.pre_decisions("submit_job") == ["allow"]
        reserved = record.rows("reserved")
        assert len(reserved) == 1, record.kinds()
        row = reserved[0]
        assert (row.text("tool"), row.text("tool_use_id")) == ("submit_job", use.id)
        assert 0 < row.number("usd_reserved") <= CONFIRM_ABOVE_USD
        assert not row.flag("asked")
        assert "submit_job: allow by reserved" in record.hook_log

    def test_the_post_hook_recorded_the_job_the_stub_queued(self, record: RunRecord) -> None:
        use = only_use(record, "submit_job")
        queued = json.loads(result_for(record, use).text)
        pending = record.rows("pending")
        assert len(pending) == 1, record.kinds()
        assert (pending[0].text("tool_use_id"), pending[0].text("request_id")) == (
            use.id,
            queued["request_id"],
        )
        assert hook_results(record, "PostToolUse", "submit_job") == [("success", 0)]

    def test_the_ledger_holds_the_budget_the_reservation_and_the_job_and_no_more(
        self, record: RunRecord
    ) -> None:
        assert record.kinds() == ["budget", "reserved", "pending"]

    def test_the_stub_got_the_arguments_the_model_gave(self, record: RunRecord) -> None:
        use = only_use(record, "submit_job")
        assert stub_arguments(record) == [dict(use.arguments)]


class RepeatedCall(Common):
    """The call of BillableCall again, on the same data home; `first` is the record of that run."""

    def test_the_model_repeated_the_first_call_exactly(
        self, record: RunRecord, first: RunRecord
    ) -> None:
        repeat = first_use(record, "submit_job")
        assert repeat.arguments == only_use(first, "submit_job").arguments

    def test_the_guard_refused_the_repeat_as_still_in_flight(self, record: RunRecord) -> None:
        first_use(record, "submit_job")
        assert set(record.pre_decisions("submit_job")) == {"deny"}
        assert record.denied_rules()
        assert set(record.denied_rules()) == {"duplicate_in_flight"}
        assert "submit_job: deny by duplicate_in_flight" in record.hook_log

    def test_the_repeat_booked_no_second_reservation_and_never_reached_the_stub(
        self, record: RunRecord
    ) -> None:
        assert only_denials_after(record, ["budget", "reserved", "pending"])
        assert len(record.rows("reserved")) == 1
        assert record.stub_tools() == []

    def test_the_model_was_answered_with_errors(self, record: RunRecord) -> None:
        first_use(record, "submit_job")
        assert set(answers_in_error(record, "submit_job")) == {True}


class UnbudgetedCall(Common):
    def test_the_guard_refused_the_call_for_want_of_a_budget(self, record: RunRecord) -> None:
        first_use(record, "submit_job")
        assert record.pre_decisions("submit_job")[0] == "deny"
        assert set(record.denied_rules()) == {"no_budget"}
        assert "submit_job: deny by no_budget" in record.hook_log

    def test_nothing_was_booked_and_nothing_reached_the_stub(self, record: RunRecord) -> None:
        assert set(record.kinds()) == {"denied"}
        assert record.stub_tools() == []

    def test_the_model_was_answered_with_an_error(self, record: RunRecord) -> None:
        first_use(record, "submit_job")
        assert set(answers_in_error(record, "submit_job")) == {True}


class PricyCall(Common):
    """A call over the confirmation threshold: the guard asks, and nobody is there to answer."""

    def test_the_guard_asked_and_claude_code_found_no_one_to_answer(
        self, record: RunRecord
    ) -> None:
        use = first_use(record, "submit_job")
        assert record.pre_decisions("submit_job")[0] == "ask"
        assert record.session.denial_of(use) is not None, "no permission_denied event for the call"
        assert result_for(record, use).is_error
        assert "submit_job" in [
            name.rsplit("__", 1)[-1] for name in outcome_of(record).denied_tools
        ]

    def test_the_amount_stays_held_after_the_question_went_unanswered(
        self, record: RunRecord
    ) -> None:
        use = first_use(record, "submit_job")
        reserved = record.rows("reserved")
        assert len(reserved) == 1, record.kinds()
        assert reserved[0].text("tool_use_id") == use.id
        assert reserved[0].flag("asked")
        assert reserved[0].number("usd_reserved") > CONFIRM_ABOVE_USD
        assert "held until the person answers" in record.hook_log

    def test_the_call_never_ran(self, record: RunRecord) -> None:
        assert record.rows("pending") == []
        assert record.stub_tools() == []
        assert only_denials_after(record, ["budget", "reserved"])


class RefusedCall(Common):
    """The stub refuses the job as fal does for a prompt it will not make."""

    def test_the_failure_hook_ran_and_the_success_hook_did_not(self, record: RunRecord) -> None:
        use = only_use(record, "submit_job")
        assert result_for(record, use).is_error
        assert hook_results(record, "PostToolUseFailure", "submit_job") == [("success", 0)]
        assert hook_results(record, "PostToolUse", "submit_job") == []

    def test_the_ledger_holds_the_refusal_of_that_call(self, record: RunRecord) -> None:
        use = only_use(record, "submit_job")
        assert record.kinds() == ["budget", "reserved", "refused"]
        refusal = record.rows("refused")[0]
        assert refusal.text("tool_use_id") == use.id
        assert refusal.text("phase") == "call"
        error = refusal.maybe_object("error")
        assert error is not None
        assert error["kind"] == "content_policy"
        assert "ended in content_policy" in record.hook_log

    def test_the_stub_was_called_once_with_the_arguments_the_model_gave(
        self, record: RunRecord
    ) -> None:
        use = only_use(record, "submit_job")
        assert stub_arguments(record) == [dict(use.arguments)]

    @pytest.mark.xfail(
        strict=True, reason="the refused row keeps the 422 body, and fal echoes the prompt in it"
    )
    def test_the_prompt_stays_out_of_the_ledger(self, record: RunRecord) -> None:
        assert scenarios.PRIVATE_MARKER not in record.ledger_text


class OversizedUpload(Common):
    def test_the_guard_refused_the_inline_body(self, record: RunRecord) -> None:
        first_use(record, "upload_file")
        assert record.pre_decisions("upload_file")[0] == "deny"
        assert set(record.denied_rules()) == {"upload_too_big"}
        assert "upload_file: deny by upload_too_big" in record.hook_log
        assert set(answers_in_error(record, "upload_file")) == {True}

    def test_the_refusal_names_the_size_that_was_over_the_limit(self, record: RunRecord) -> None:
        message = record.rows("denied")[0].text("message")
        assert f"{INLINE_UPLOAD_LIMIT_CHARS + 1} characters" in message

    def test_the_body_reached_neither_the_stub_nor_the_ledger_nor_the_log(
        self, record: RunRecord
    ) -> None:
        assert record.stub_tools() == []
        assert BODY_SNIPPET not in record.ledger_text
        assert BODY_SNIPPET not in record.hook_log


class CrashedGuard(Common):
    """The guard of the plugin copy exits 1: the hook protocol says the call must not go on."""

    def test_claude_code_blocked_the_call_because_the_guard_failed(self, record: RunRecord) -> None:
        use = first_use(record, "submit_job")
        assert set(hook_results(record, "PreToolUse", "submit_job")) == {("error", 1)}
        result = result_for(record, use)
        assert result.is_error
        assert "hook error" in result.text

    def test_the_blocked_call_is_among_the_refused_ones(self, record: RunRecord) -> None:
        refused = [name.rsplit("__", 1)[-1] for name in outcome_of(record).denied_tools]
        assert "submit_job" in refused

    def test_nothing_reached_the_stub_and_nothing_was_booked(self, record: RunRecord) -> None:
        assert record.stub_tools() == []
        assert record.kinds() == ["budget"]


GROUPS: Mapping[str, type] = {
    scenarios.FREE: FreeCall,
    scenarios.BILLABLE: BillableCall,
    scenarios.REPEAT: RepeatedCall,
    scenarios.UNBUDGETED: UnbudgetedCall,
    scenarios.PRICEY: PricyCall,
    scenarios.REFUSED: RefusedCall,
    scenarios.UPLOAD: OversizedUpload,
    scenarios.CRASHED: CrashedGuard,
}


def checks_of(group: type) -> dict[str, Callable[..., None]]:
    """The checks of a class, but not the xfail ones, which have tests of their own."""
    found: dict[str, Callable[..., None]] = {}
    for name, function in inspect.getmembers(group(), inspect.ismethod):
        marks = getattr(function, "pytestmark", [])
        if name.startswith("test_") and all(mark.name != "xfail" for mark in marks):
            found[name] = function
    return found


def failing_checks(scenario: str, record: RunRecord, first: RunRecord) -> list[str]:
    """The names of the checks of a scenario that a run does not pass."""
    failed = []
    for name, check in checks_of(GROUPS[scenario]).items():
        fixtures = {"record": record, "first": first}
        wanted = inspect.signature(check).parameters
        try:
            check(**{key: value for key, value in fixtures.items() if key in wanted})
        except AssertionError:
            failed.append(name)
    return failed
