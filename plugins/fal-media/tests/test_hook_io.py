"""Hook input and output: recorded payloads, refusals, the fal matcher, the verdict JSON."""

from __future__ import annotations

import json
import re

import pytest
from fal_hook_docs import (
    FAL_PREFIX,
    FAL_TOOL_NAMES,
    OTHER_TOOL_NAMES,
    encoded,
    fal_payload,
    real_payload,
    session_end_payload,
    session_start_payload,
)
from falkit.hook_io import (
    EXIT_BLOCK,
    FAL_TOOL_PATTERN,
    MAX_CONTEXT,
    MAX_INPUT_CHARS,
    MAX_REASON,
    HookInputError,
    SessionEnd,
    SessionStart,
    ToolCall,
    context_json,
    decision_json,
    parse_payload,
    parse_session_end,
    parse_session_start,
)


def call(tool_name: str, server_name: str | None = None) -> ToolCall:
    return ToolCall(tool_name, "toolu_1", {}, server_name=server_name)


class TestRecordedPayloads:
    def test_a_pre_input_of_a_text_tool_is_read_whole(self) -> None:
        payload = parse_payload(real_payload("pre_text_tool.json"), "PreToolUse")

        assert payload.call == ToolCall(
            tool_name="mcp__plugin_toy_toy__ping",
            tool_use_id="toolu_012GMBhvMDHQgScRdeNRZF7u",
            tool_input={"msg": "a"},
            cwd="/home/user/project",
            session_id="11111111-2222-4333-8444-555555555555",
            permission_mode="default",
            server_name="plugin:toy:toy",
        )
        assert (payload.response, payload.error, payload.is_interrupt) == (None, None, False)

    def test_a_post_input_keeps_the_array_of_content_blocks_as_it_came(self) -> None:
        payload = parse_payload(real_payload("post_text_blocks.json"), "PostToolUse")

        assert isinstance(payload.response, list)
        assert payload.response[0]["type"] == "text"
        assert json.loads(payload.response[0]["text"])["request_id"] == "req-0001"
        assert payload.duration_ms == 2.0

    def test_a_post_input_of_a_tool_with_an_output_schema_keeps_the_string_as_it_came(self) -> None:
        payload = parse_payload(real_payload("post_structured_string.json"), "PostToolUse")

        assert isinstance(payload.response, str)
        assert json.loads(payload.response)["request_id"] == "req-0002"

    def test_a_failure_input_carries_the_error_text_and_no_result(self) -> None:
        payload = parse_payload(real_payload("failure_text_error.json"), "PostToolUseFailure")

        assert payload.error == "upstream exploded: 422 content_policy_violation"
        assert (payload.response, payload.is_interrupt, payload.duration_ms) == (None, False, 1.0)

    def test_a_bash_input_is_read_and_is_not_a_fal_call(self) -> None:
        payload = parse_payload(real_payload("pre_bash.json"), "PreToolUse")

        assert payload.call.tool_name == "Bash"
        assert payload.call.server_name is None
        assert not payload.call.is_fal

    def test_a_recorded_call_of_another_server_is_not_a_fal_call(self) -> None:
        assert not parse_payload(real_payload("pre_text_tool.json"), "PreToolUse").call.is_fal


class TestParseRefusals:
    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            ("", "the hook input is not valid JSON"),
            ("{", "the hook input is not valid JSON"),
            ('{"a": 1, "a": 2}', "appears twice"),
            (
                '{"tool_name": "t", "tool_use_id": "u", "duration_ms": 1' + "0" * 400 + "}",
                r"not valid JSON: 1000+\.\.\. \(401 characters\) is not a finite JSON number",
            ),
            ("[1]", "must be a JSON object, not list"),
            ('"text"', "must be a JSON object, not str"),
            ("null", "must be a JSON object, not NoneType"),
            ("x" * (MAX_INPUT_CHARS + 1), "is longer than 2000000 characters"),
        ],
    )
    def test_text_that_is_not_one_json_object_is_refused(self, raw: str, message: str) -> None:
        with pytest.raises(HookInputError, match=message):
            parse_payload(raw, "PreToolUse")

    def test_an_input_of_exactly_the_limit_is_still_read(self) -> None:
        frame = json.dumps({"tool_name": "t", "tool_use_id": "u", "pad": ""})
        raw = frame.replace('"pad": ""', '"pad": "' + "x" * (MAX_INPUT_CHARS - len(frame)) + '"')

        assert len(raw) == MAX_INPUT_CHARS
        assert parse_payload(raw, "PreToolUse").call.tool_name == "t"

    def test_an_input_for_another_event_is_refused(self) -> None:
        with pytest.raises(
            HookInputError, match=r"expected a PostToolUse input, got the event 'PreToolUse'"
        ):
            parse_payload(real_payload("pre_text_tool.json"), "PostToolUse")

    def test_an_input_that_names_no_event_is_read_as_the_event_asked_for(self) -> None:
        raw = json.dumps({"tool_name": "t", "tool_use_id": "u"})

        assert parse_payload(raw, "PostToolUse").event == "PostToolUse"

    @pytest.mark.parametrize("key", ["tool_name", "tool_use_id"])
    @pytest.mark.parametrize("value", [None, "", "  ", 5, ["x"]])
    def test_a_call_without_a_usable_name_or_id_is_refused(self, key: str, value: object) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", key: value}

        with pytest.raises(HookInputError, match=f"the hook input has no {key}"):
            parse_payload(json.dumps(data), "PreToolUse")

    @pytest.mark.parametrize("key", ["tool_name", "tool_use_id"])
    def test_a_call_with_a_missing_key_is_refused(self, key: str) -> None:
        data = {"tool_name": "t", "tool_use_id": "u"}
        del data[key]

        with pytest.raises(HookInputError, match=f"the hook input has no {key}"):
            parse_payload(json.dumps(data), "PreToolUse")


class TestSessionEndInput:
    def test_the_session_that_ended_and_how_are_read(self) -> None:
        raw = encoded(session_end_payload("sess-9", "clear"))

        assert parse_session_end(raw) == SessionEnd("sess-9", "clear")

    def test_the_session_id_is_kept_as_it_came_whatever_its_letters(self) -> None:
        raw = encoded(session_end_payload("сессия 1"))

        assert parse_session_end(raw).session_id == "сессия 1"

    def test_a_reason_may_be_missing(self) -> None:
        assert parse_session_end(encoded(session_end_payload(reason=None))).reason is None

    @pytest.mark.parametrize("reason", [5, ["x"], {"a": 1}, True, None])
    def test_a_reason_that_is_no_text_reads_as_missing(self, reason: object) -> None:
        raw = json.dumps({"session_id": "s", "reason": reason})

        assert parse_session_end(raw) == SessionEnd("s", None)

    def test_the_other_common_fields_are_not_needed(self) -> None:
        assert parse_session_end('{"session_id": "s"}') == SessionEnd("s", None)


class TestSessionStartInput:
    def test_the_source_and_the_working_folder_are_read(self) -> None:
        raw = encoded(session_start_payload("resume", "/films/harbour"))

        assert parse_session_start(raw) == SessionStart("resume", "/films/harbour", "sess-1")

    @pytest.mark.parametrize("value", [5, ["x"], {"a": 1}, True, None])
    def test_a_field_that_is_no_text_reads_as_missing(self, value: object) -> None:
        raw = json.dumps({"source": value, "cwd": value, "session_id": value})

        assert parse_session_start(raw) == SessionStart()

    def test_an_input_of_another_event_is_refused(self) -> None:
        raw = encoded(session_end_payload())

        with pytest.raises(HookInputError, match="expected a SessionStart input"):
            parse_session_start(raw)

    @pytest.mark.parametrize("raw", ["", "[]", "{not json"])
    def test_an_input_that_is_no_object_is_refused(self, raw: str) -> None:
        with pytest.raises(HookInputError):
            parse_session_start(raw)


class TestSessionStartContext:
    def test_the_text_goes_to_claude_as_context_of_the_session_start(self) -> None:
        line = context_json("ledger: \u00e9 here\nrun state: none")

        assert line.isascii()
        assert "\n" not in line
        assert json.loads(line) == {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "ledger: \u00e9 here\nrun state: none",
            }
        }

    def test_text_at_the_cap_is_kept_whole(self) -> None:
        text = "x" * MAX_CONTEXT

        assert json.loads(context_json(text))["hookSpecificOutput"]["additionalContext"] == text

    def test_longer_text_is_cut_to_the_cap_with_a_mark(self) -> None:
        context = json.loads(context_json("x" * (MAX_CONTEXT + 1)))["hookSpecificOutput"][
            "additionalContext"
        ]

        assert len(context) == MAX_CONTEXT
        assert context.endswith("...[fal-media context cut]")

    @pytest.mark.parametrize("text", ["", "  \n", None])
    def test_no_text_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="needs text"):
            context_json(text)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", [None, "", "  ", "\n", 5, ["x"], {"a": 1}])
    def test_an_input_without_a_usable_session_is_refused(self, value: object) -> None:
        raw = json.dumps({"session_id": value, "reason": "other"})

        with pytest.raises(HookInputError, match="the hook input has no session_id"):
            parse_session_end(raw)

    def test_an_input_with_no_session_key_is_refused(self) -> None:
        with pytest.raises(HookInputError, match="the hook input has no session_id"):
            parse_session_end('{"reason": "other"}')

    def test_an_input_for_another_event_is_refused(self) -> None:
        with pytest.raises(
            HookInputError, match=r"expected a SessionEnd input, got the event 'PreToolUse'"
        ):
            parse_session_end(real_payload("pre_text_tool.json"))

    def test_an_input_that_names_no_event_is_read_as_a_session_end(self) -> None:
        assert parse_session_end('{"session_id": "s"}').session_id == "s"

    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            ("", "the hook input is not valid JSON"),
            ("{", "the hook input is not valid JSON"),
            ('{"session_id": "a", "session_id": "b"}', "appears twice"),
            ("[1]", "must be a JSON object, not list"),
            ("null", "must be a JSON object, not NoneType"),
            ("x" * (MAX_INPUT_CHARS + 1), "is longer than 2000000 characters"),
        ],
    )
    def test_text_that_is_not_one_json_object_is_refused(self, raw: str, message: str) -> None:
        with pytest.raises(HookInputError, match=message):
            parse_session_end(raw)

    @pytest.mark.parametrize("session_id", ["", "  ", "\n\t"])
    def test_a_session_end_cannot_be_made_without_a_session(self, session_id: str) -> None:
        with pytest.raises(ValueError, match="needs the id of the session that ended"):
            SessionEnd(session_id)


class TestOptionalFields:
    BARE = json.dumps({"tool_name": "t", "tool_use_id": "u"})

    def test_a_bare_input_has_empty_defaults(self) -> None:
        payload = parse_payload(self.BARE, "PreToolUse")

        assert payload.call == ToolCall("t", "u", {})
        assert (payload.response, payload.error, payload.is_interrupt, payload.duration_ms) == (
            None,
            None,
            False,
            None,
        )

    @pytest.mark.parametrize("arguments", [None, [], "x", 5])
    def test_a_tool_input_that_is_no_object_reads_as_empty(self, arguments: object) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", "tool_input": arguments}

        assert parse_payload(json.dumps(data), "PreToolUse").call.tool_input == {}

    @pytest.mark.parametrize("field", ["cwd", "session_id", "permission_mode"])
    @pytest.mark.parametrize("value", [5, ["x"], None, {"a": 1}])
    def test_a_text_field_of_another_type_reads_as_missing(self, field: str, value: object) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", field: value}
        call = parse_payload(json.dumps(data), "PreToolUse").call

        assert (call.cwd, call.session_id, call.permission_mode) == (None, None, None)

    @pytest.mark.parametrize(
        "server", [None, "plugin:fal-media:fal", ["x"], {"source": "plugin"}, {"name": 5}]
    )
    def test_a_server_entry_without_a_text_name_reads_as_no_server(self, server: object) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", "mcp_server": server}

        assert parse_payload(json.dumps(data), "PreToolUse").call.server_name is None

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [(3, 3.0), (2.5, 2.5), (0, 0.0), (True, None), ("3", None), (None, None)],
    )
    def test_the_duration_is_a_finite_number_or_nothing(
        self, raw: object, expected: float | None
    ) -> None:
        text = json.dumps({"tool_name": "t", "tool_use_id": "u", "duration_ms": raw})

        assert parse_payload(text, "PostToolUse").duration_ms == expected

    @pytest.mark.parametrize(
        ("raw", "expected"), [(True, True), (False, False), ("true", False), (1, False)]
    )
    def test_only_a_true_interrupt_flag_counts(self, raw: object, expected: bool) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", "is_interrupt": raw}

        assert parse_payload(json.dumps(data), "PostToolUseFailure").is_interrupt is expected

    @pytest.mark.parametrize("error", [5, ["x"], {"a": 1}])
    def test_an_error_that_is_no_text_reads_as_missing(self, error: object) -> None:
        data = {"tool_name": "t", "tool_use_id": "u", "error": error}

        assert parse_payload(json.dumps(data), "PostToolUseFailure").error is None


class TestMatcher:
    @pytest.mark.parametrize("name", FAL_TOOL_NAMES)
    def test_the_pattern_of_hooks_json_takes_the_tools_of_a_fal_server(self, name: str) -> None:
        assert re.search(FAL_TOOL_PATTERN, name)

    @pytest.mark.parametrize("name", OTHER_TOOL_NAMES)
    def test_the_pattern_of_hooks_json_leaves_every_other_tool_alone(self, name: str) -> None:
        assert not re.search(FAL_TOOL_PATTERN, name)

    @pytest.mark.parametrize("name", FAL_TOOL_NAMES)
    def test_a_tool_of_a_fal_server_is_a_fal_call(self, name: str) -> None:
        assert call(name).is_fal

    @pytest.mark.parametrize("name", OTHER_TOOL_NAMES)
    def test_any_other_tool_is_not_a_fal_call_without_a_fal_server(self, name: str) -> None:
        assert not call(name, server_name=None).is_fal

    @pytest.mark.parametrize(
        "server",
        ["fal", "plugin:fal-media:fal", "FAL", "fal-ai", "my.fal.server", "plugin:x:fal_copy"],
    )
    def test_a_server_that_calls_itself_fal_makes_any_tool_name_a_fal_call(
        self, server: str
    ) -> None:
        assert call("mcp__other__run_model", server_name=server).is_fal

    @pytest.mark.parametrize(
        "server",
        [
            "",
            "plugin:toy:toy",
            "falcon",
            "fallback",
            "plugin:linear:linear",
            "fal2",
            "ofal",
            "davinci-resolve",
        ],
    )
    def test_a_server_without_the_word_fal_does_not(self, server: str) -> None:
        assert not call("mcp__other__run_model", server_name=server).is_fal

    def test_the_fal_prefix_of_the_test_payloads_matches_the_pattern(self) -> None:
        assert re.search(FAL_TOOL_PATTERN, FAL_PREFIX + "run_model")


class TestBlocking:
    def test_claude_code_blocks_a_call_on_exit_code_two_and_no_other(self) -> None:
        assert EXIT_BLOCK == 2


class TestDecisionJson:
    def test_the_answer_has_the_shape_claude_code_reads(self) -> None:
        output = json.loads(decision_json("deny", "no budget"))

        assert output == {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "no budget",
            }
        }

    @pytest.mark.parametrize("decision", ["allow", "deny", "ask"])
    def test_each_decision_is_passed_on_as_it_is(self, decision: str) -> None:
        output = json.loads(decision_json(decision, "r"))  # type: ignore[arg-type]

        assert output["hookSpecificOutput"]["permissionDecision"] == decision

    def test_the_line_is_compact_ascii_without_a_newline(self) -> None:
        accent = "\N{LATIN SMALL LETTER E WITH ACUTE}"

        line = decision_json("ask", f"a {accent} b\nc")

        assert line.isascii()
        assert "\n" not in line
        assert ": " not in line
        assert json.loads(line)["hookSpecificOutput"]["permissionDecisionReason"] == (
            f"a {accent} b c"
        )

    def test_a_long_reason_is_cut(self) -> None:
        reason = json.loads(decision_json("deny", "x" * 5000))["hookSpecificOutput"][
            "permissionDecisionReason"
        ]

        assert len(reason) == 800
        assert MAX_REASON == 800
        assert reason.endswith("...")

    def test_a_built_payload_round_trips_through_the_parser(self) -> None:
        raw = encoded(fal_payload("pre", "run_model", {"endpoint_id": "e", "input": {"a": 1}}))

        found = parse_payload(raw, "PreToolUse").call

        assert (found.tool_name, found.tool_input, found.server_name) == (
            FAL_PREFIX + "run_model",
            {"endpoint_id": "e", "input": {"a": 1}},
            "plugin:fal-media:fal",
        )
        assert found.is_fal
