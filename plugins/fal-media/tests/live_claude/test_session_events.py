"""The stream-json reader keeps the facts the live tests judge and drops the account fields."""

from __future__ import annotations

import json

import pytest
from live_claude.session_events import (
    STORED_STRING_LIMIT,
    HookRun,
    Init,
    Json,
    Session,
    parse_line,
    storable,
)
from live_claude.stream_samples import (
    ACCOUNT_FIELDS,
    PREFIX,
    SERVER,
    STUB_TOOLS,
    decision_output,
    denied_event,
    hook_event,
    init_event,
    result_event,
    tool_result_event,
    tool_use_event,
)

CALL: Json = {"endpoint_id": "fal-ai/flux/dev", "input": {"prompt": "a kite"}}


def hook(
    stdout: str = "", exit_code: int | None = 0, outcome: str = "success", stderr: str = ""
) -> HookRun:
    """The hook run a one-event session reports for the given hook_response fields."""
    event = hook_event("PreToolUse", "submit_job", stdout, exit_code, outcome, stderr)
    return Session.from_events([event]).hooks[0]


class TestInit:
    def test_it_reads_the_tools_servers_and_plugins_of_the_session(self) -> None:
        init = Init.of(init_event())

        assert init.tools == STUB_TOOLS
        assert [(s.name, s.status) for s in init.servers] == [(SERVER, "connected")]
        assert init.plugins[0] == "fal-media"
        assert (init.version, init.api_key_source) == ("2.1.311", "ANTHROPIC_API_KEY")

    def test_an_empty_event_gives_an_empty_session_not_an_error(self) -> None:
        init = Init.of({"type": "system", "subtype": "init"})

        assert (init.tools, init.servers, init.plugins, init.plugin_errors) == ((), (), (), ())

    def test_a_malformed_server_list_is_read_as_no_servers(self) -> None:
        init = Init.of({**init_event(), "mcp_servers": "oops", "plugins": [3, {"name": "x"}]})

        assert (init.servers, init.plugins) == ((), ("x",))

    def test_plugin_errors_are_kept_as_text(self) -> None:
        init = Init.of({**init_event(), "plugin_errors": [{"plugin": "fal-media", "error": "x"}]})

        assert json.loads(init.plugin_errors[0]) == {"plugin": "fal-media", "error": "x"}

    def test_the_sanitized_form_has_only_whitelisted_fields(self) -> None:
        kept = Init.of(init_event()).sanitized()

        assert set(kept) == {
            "claude_code_version",
            "model",
            "permissionMode",
            "apiKeySource",
            "tools",
            "skills",
            "agents",
            "capabilities",
            "mcp_servers",
            "plugins",
            "plugin_errors",
            "slash_commands",
        }

    @pytest.mark.parametrize("name", ACCOUNT_FIELDS)
    def test_no_account_field_survives_sanitizing(self, name: str) -> None:
        assert name not in Init.of(init_event()).sanitized()

    def test_plugin_paths_are_not_kept(self) -> None:
        assert "/plugins/" not in json.dumps(Init.of(init_event()).sanitized())

    def test_a_stored_init_reads_back_as_the_init_it_was_made_from(self) -> None:
        live = Init.of(
            {**init_event(), "plugin_errors": [{"plugin": "x"}], "slash_commands": ["a"]}
        )

        stored = storable(init_event())
        assert stored is not None
        again = Init.of(stored)

        assert (again.tools, again.servers, again.plugins) == (
            live.tools,
            live.servers,
            live.plugins,
        )
        assert (again.version, again.api_key_source) == (live.version, live.api_key_source)

    def test_the_errors_and_the_command_count_of_a_stored_init_survive(self) -> None:
        live = Init.of(
            {**init_event(), "plugin_errors": [{"plugin": "x"}], "slash_commands": ["a", "b"]}
        )

        again = Init.of(live.sanitized())

        assert (again.plugin_errors, again.commands) == (live.plugin_errors, 2)


class TestToolCalls:
    def test_a_use_and_its_result_are_paired_by_id(self) -> None:
        session = Session.from_events(
            [tool_use_event("t1", "submit_job", CALL), tool_result_event("t1", "queued")]
        )

        use = session.uses_of("submit_job")[0]
        result = session.result_of(use)

        assert (use.arguments, result.text if result else None) == (CALL, "queued")

    def test_a_result_given_as_text_blocks_is_joined(self) -> None:
        session = Session.from_events(
            [
                tool_use_event("t1", "search_models", {}),
                tool_result_event("t1", "ab", as_blocks=True),
            ]
        )

        assert session.tool_results[0].text == "ab"

    def test_an_error_result_is_flagged_and_a_good_one_is_not(self) -> None:
        session = Session.from_events(
            [tool_result_event("t1", "no", is_error=True), tool_result_event("t2", "yes")]
        )

        assert [r.is_error for r in session.tool_results] == [True, False]

    def test_a_use_nobody_answered_has_no_result(self) -> None:
        session = Session.from_events([tool_use_event("t1", "submit_job", CALL)])

        assert session.result_of(session.tool_uses[0]) is None

    def test_uses_are_found_by_the_short_name_and_a_longer_name_is_another_tool(self) -> None:
        session = Session.from_events(
            [tool_use_event("t1", "submit_job", CALL), tool_use_event("t2", "submit_jobs", {})]
        )

        assert [use.id for use in session.uses_of("submit_job")] == ["t1"]

    def test_an_input_that_is_not_an_object_becomes_empty(self) -> None:
        block: Json = {"type": "tool_use", "id": "t1", "name": PREFIX + "submit_job", "input": "x"}
        event: Json = {"type": "assistant", "message": {"content": [block]}}

        assert Session.from_events([event]).tool_uses[0].arguments == {}

    def test_a_message_without_content_adds_nothing(self) -> None:
        session = Session.from_events([{"type": "assistant"}, {"type": "user", "message": {}}])

        assert (session.tool_uses, session.tool_results) == ([], [])


class TestHooks:
    def test_a_hook_run_keeps_its_event_tool_outcome_and_exit_code(self) -> None:
        run = hook(stdout="", exit_code=1, outcome="error", stderr="boom")

        assert (run.event, run.tool, run.outcome, run.exit_code, run.stderr) == (
            "PreToolUse",
            "submit_job",
            "error",
            1,
            "boom",
        )

    def test_a_missing_exit_code_stays_unknown(self) -> None:
        assert hook(exit_code=None).exit_code is None

    @pytest.mark.parametrize("decision", ["allow", "deny", "ask"])
    def test_the_decision_and_reason_come_from_the_printed_json(self, decision: str) -> None:
        run = hook(stdout=decision_output(decision, "why"))

        assert (run.decision, run.reason) == (decision, "why")

    @pytest.mark.parametrize(
        "stdout", ["", "not json", "[1]", '{"hookSpecificOutput": 3}', '{"hookSpecificOutput": {}}']
    )
    def test_no_decision_is_read_from_output_that_is_not_one(self, stdout: str) -> None:
        assert hook(stdout=stdout).decision is None

    def test_hooks_are_selected_by_event_and_by_tool(self) -> None:
        session = Session.from_events(
            [
                hook_event("PreToolUse", "submit_job"),
                hook_event("PostToolUse", "submit_job"),
                hook_event("PreToolUse", "submit_jobs"),
            ]
        )

        assert [(h.event, h.tool) for h in session.hooks_of("PreToolUse", "submit_job")] == [
            ("PreToolUse", "submit_job")
        ]
        assert len(session.hooks_of("PreToolUse")) == 2


class TestDenials:
    def test_a_denial_is_kept_with_its_tool_and_reason(self) -> None:
        session = Session.from_events([denied_event("t1", "submit_job", "needs approval")])

        denial = session.denials[0]

        assert (denial.tool_use_id, denial.tool, denial.reason_type, denial.message) == (
            "t1",
            "submit_job",
            "asyncAgent",
            "needs approval",
        )

    def test_the_denial_of_a_use_is_found_by_its_id_only(self) -> None:
        session = Session.from_events(
            [
                tool_use_event("t1", "submit_job", CALL),
                tool_use_event("t2", "submit_job", CALL),
                denied_event("t2", "submit_job"),
            ]
        )
        first, second = session.tool_uses

        assert (session.denial_of(first), session.denial_of(second) is not None) == (None, True)


class TestOutcome:
    def test_cost_turns_and_the_denied_tools_are_read(self) -> None:
        outcome = Session.from_events(
            [result_event(0.0123, 4, ("submit_job", "upload_file"))]
        ).outcome

        assert outcome is not None
        assert (outcome.cost_usd, outcome.turns, outcome.denied_tools) == (
            0.0123,
            4,
            (PREFIX + "submit_job", PREFIX + "upload_file"),
        )

    def test_a_whole_dollar_cost_is_read_as_a_number(self) -> None:
        outcome = Session.from_events([{"type": "result", "total_cost_usd": 1}]).outcome

        assert outcome is not None
        assert outcome.cost_usd == 1.0

    def test_a_result_without_a_cost_costs_nothing(self) -> None:
        outcome = Session.from_events([{"type": "result", "subtype": "success"}]).outcome

        assert outcome is not None
        assert (outcome.cost_usd, outcome.turns) == (0.0, 0)

    def test_an_error_subtype_is_an_error(self) -> None:
        outcome = Session.from_events([result_event(subtype="error_max_budget_usd")]).outcome

        assert outcome is not None
        assert (outcome.subtype, outcome.is_error) == ("error_max_budget_usd", True)

    def test_a_session_that_never_finished_has_no_outcome(self) -> None:
        assert Session.from_events([init_event()]).outcome is None


class TestCounting:
    def test_events_are_counted_by_type_and_subtype(self) -> None:
        session = Session.from_events(
            [
                init_event(),
                hook_event("PreToolUse", "x"),
                hook_event("PreToolUse", "x"),
                result_event(),
            ]
        )

        assert dict(session.seen) == {
            "system/init": 1,
            "system/hook_response": 2,
            "result/success": 1,
        }


class TestParsing:
    @pytest.mark.parametrize("line", ["", "\n", "not json", "[1, 2]", "3", '"text"'])
    def test_a_line_that_is_not_an_event_is_skipped(self, line: str) -> None:
        assert parse_line(line) is None

    def test_a_json_object_is_an_event(self) -> None:
        assert parse_line('{"type": "result"}\n') == {"type": "result"}


class TestStoring:
    @pytest.mark.parametrize("kind", ["rate_limit_event", "stream_event"])
    def test_events_about_the_plan_are_dropped(self, kind: str) -> None:
        assert storable({"type": kind, "info": "x"}) is None

    def test_an_ordinary_event_is_kept_as_it_is(self) -> None:
        event = hook_event("PreToolUse", "submit_job", decision_output("allow"))

        assert storable(event) == event

    def test_a_long_text_is_cut_and_its_length_kept(self) -> None:
        event = tool_use_event("t1", "upload_file", {"data": "A" * (STORED_STRING_LIMIT + 1)})

        stored = json.dumps(storable(event))

        assert f"...[{STORED_STRING_LIMIT + 1} chars]" in stored
        assert "A" * (STORED_STRING_LIMIT + 1) not in stored

    def test_a_text_at_the_limit_is_not_cut(self) -> None:
        event = tool_use_event("t1", "upload_file", {"data": "A" * STORED_STRING_LIMIT})

        assert storable(event) == event

    def test_the_init_event_is_stored_as_its_whitelist(self) -> None:
        stored = storable(init_event())

        assert stored is not None
        assert (stored["type"], stored["subtype"], stored["tools"]) == (
            "system",
            "init",
            list(STUB_TOOLS),
        )
        assert "account" not in stored
        assert "someone@example.com" not in json.dumps(stored)

    def test_storing_leaves_the_original_event_whole(self) -> None:
        body = "A" * 5000
        event = tool_use_event("t1", "upload_file", {"data": body})

        storable(event)

        assert body in json.dumps(event)
