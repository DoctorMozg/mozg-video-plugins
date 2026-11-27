"""hooks/hooks.json: which tools and sessions reach the hooks, how they start, how they fail."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import Any

import pytest
from fal_hook_docs import FAL_TOOL_NAMES, OTHER_TOOL_NAMES
from falkit.hook_io import FAL_TOOL_PATTERN

PLUGIN = Path(__file__).resolve().parents[1]
ALL_HOOKS = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]


def _is_refresh(group: dict[str, Any]) -> bool:
    return any("refresh.py" in hook["command"] for hook in group["hooks"])


# The spend guard's registrations; the review-page refresh has its own tests at the end.
HOOKS = {
    event: [group for group in groups if not _is_refresh(group)]
    for event, groups in ALL_HOOKS.items()
}
REFRESH = [group for groups in ALL_HOOKS.values() for group in groups if _is_refresh(group)]
# Which argument of guard.py answers which Claude Code event.
MODES = {
    "PreToolUse": "pre",
    "PostToolUse": "post",
    "PostToolUseFailure": "fail",
    "SessionEnd": "end",
    "SessionStart": "start",
}
SESSION_EVENTS = ("SessionEnd", "SessionStart")
# The events of a tool call, where a matcher picks the tools of a fal server.
TOOL_EVENTS = [event for event in MODES if event not in SESSION_EVENTS]
# A matcher of letters and `|` alone is a list of exact sources to Claude Code.
START_SOURCES = ("compact", "resume")
OTHER_SOURCES = ("startup", "clear", "fork", "compact|resume", "resume2")
# Python's regex dialect has these; JavaScript's, which Claude Code uses, does not.
PYTHON_ONLY = ["(?P<", "(?P=", "(?i", "(?s", "(?x", "\\A", "\\Z", "(?>", "*+", "++", "?+"]


def entries(event: str) -> list[dict[str, Any]]:
    return [hook for group in HOOKS[event] for hook in group["hooks"]]


class TestRegistration:
    def test_the_guard_is_registered_for_exactly_the_events_that_have_a_handler(self) -> None:
        assert set(HOOKS) == set(MODES)

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    def test_every_event_of_a_call_has_one_matcher_and_it_is_the_one_in_the_code(
        self, event: str
    ) -> None:
        [group] = HOOKS[event]

        assert group["matcher"] == FAL_TOOL_PATTERN

    def test_the_end_of_a_session_has_no_matcher_because_it_belongs_to_no_tool(self) -> None:
        [group] = HOOKS["SessionEnd"]

        assert "matcher" not in group

    def test_a_session_start_is_briefed_only_after_a_compaction_or_a_resume(self) -> None:
        [group] = HOOKS["SessionStart"]

        assert group["matcher"] == "|".join(START_SOURCES)
        assert re.fullmatch(r"[a-z|]+", group["matcher"])

    @pytest.mark.parametrize("source", START_SOURCES)
    def test_the_start_matcher_names_each_source_it_is_for(self, source: str) -> None:
        assert source in HOOKS["SessionStart"][0]["matcher"].split("|")

    @pytest.mark.parametrize("source", OTHER_SOURCES)
    def test_the_start_matcher_leaves_a_new_or_cleared_session_alone(self, source: str) -> None:
        assert source not in HOOKS["SessionStart"][0]["matcher"].split("|")

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    @pytest.mark.parametrize("name", FAL_TOOL_NAMES)
    def test_the_matcher_catches_the_tools_of_a_fal_server(self, event: str, name: str) -> None:
        assert re.search(HOOKS[event][0]["matcher"], name)

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    @pytest.mark.parametrize("name", OTHER_TOOL_NAMES)
    def test_the_matcher_leaves_every_other_tool_alone(self, event: str, name: str) -> None:
        assert not re.search(HOOKS[event][0]["matcher"], name)

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    @pytest.mark.parametrize("fragment", PYTHON_ONLY)
    def test_the_matcher_uses_nothing_that_javascript_regexes_lack(
        self, event: str, fragment: str
    ) -> None:
        assert fragment not in HOOKS[event][0]["matcher"]

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    def test_the_matcher_is_a_regex_to_claude_code_and_not_a_list_of_names(
        self, event: str
    ) -> None:
        # Only letters, digits, `_`, `-`, spaces, `,` and `|` make a matcher an exact name.
        assert re.search(r"[^A-Za-z0-9_\- ,|]", HOOKS[event][0]["matcher"])


class TestCommand:
    @pytest.mark.parametrize(("event", "mode"), MODES.items())
    def test_the_command_runs_the_launcher_isolated_with_the_mode_of_the_event(
        self, event: str, mode: str
    ) -> None:
        [hook] = entries(event)

        assert hook["type"] == "command"
        assert "args" not in hook
        assert shlex.split(hook["command"]) == [
            "python3",
            "-I",
            "${CLAUDE_PLUGIN_ROOT}/hooks/guard.py",
            mode,
        ]

    @pytest.mark.parametrize("event", MODES)
    def test_the_launcher_named_in_the_command_is_in_the_plugin(self, event: str) -> None:
        [hook] = entries(event)
        relative = shlex.split(hook["command"])[2].removeprefix("${CLAUDE_PLUGIN_ROOT}/")

        assert (PLUGIN / relative).is_file()

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    def test_a_hook_gets_ten_seconds_so_that_the_lock_wait_of_five_leaves_room(
        self, event: str
    ) -> None:
        [hook] = entries(event)

        assert hook["timeout"] == 10

    def test_the_start_of_a_session_gets_five_seconds_for_its_half_second_lock_wait(
        self,
    ) -> None:
        [hook] = entries("SessionStart")

        assert hook["timeout"] == 5

    def test_the_end_of_a_session_asks_for_no_time_because_claude_code_sets_that_budget(
        self,
    ) -> None:
        # A plugin's timeout does not raise the 1.5 s that SessionEnd hooks share.
        [hook] = entries("SessionEnd")

        assert "timeout" not in hook

    def test_the_hook_that_decides_blocks_the_call_when_it_fails(self) -> None:
        [hook] = entries("PreToolUse")

        assert hook["onFailure"] == "block"

    @pytest.mark.parametrize(
        "event", ["PostToolUse", "PostToolUseFailure", "SessionEnd", "SessionStart"]
    )
    def test_the_hooks_that_only_record_free_or_tell_have_no_call_left_to_block(
        self, event: str
    ) -> None:
        [hook] = entries(event)

        assert "onFailure" not in hook

    def test_nothing_else_is_registered_for_the_shell(self) -> None:
        text = json.dumps(HOOKS)

        assert '"Bash"' not in text
        assert "bash" not in text.lower()


class TestReviewPageRefresh:
    def test_one_post_hook_refreshes_after_edits_shell_calls_and_fal_tools(self) -> None:
        [group] = REFRESH
        matcher = group["matcher"]

        for name in ("Write", "Edit", "MultiEdit", "Bash", *FAL_TOOL_NAMES):
            assert re.search(matcher, name), name
        for name in ("Read", "Grep", "mcp__other__tool"):
            assert not re.search(matcher, name), name

    def test_it_is_a_post_hook_that_cannot_block_and_stays_within_its_time(self) -> None:
        [group] = REFRESH
        [hook] = group["hooks"]

        assert "args" not in hook
        assert shlex.split(hook["command"]) == [
            "python3",
            "-I",
            "-B",
            "${CLAUDE_PLUGIN_ROOT}/hooks/refresh.py",
        ]
        assert "onFailure" not in hook
        assert hook["timeout"] <= 20
        assert (PLUGIN / "hooks" / "refresh.py").is_file()
        assert any(group in ALL_HOOKS["PostToolUse"] for group in REFRESH)
