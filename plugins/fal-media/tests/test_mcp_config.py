"""The MCP entry holds no credential, so sign-in works, and the guard's matcher covers it."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fal_hook_docs import FAL_PREFIX, FAL_SERVER
from falkit.tools import ToolTable

PLUGIN = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
SERVERS = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
HOOKS = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
# The events of a tool call; SessionStart matches the reason a session started, not a tool.
TOOL_EVENTS = [event for event in HOOKS if event.startswith(("PreToolUse", "PostToolUse"))]
SERVER_KEY = next(iter(SERVERS), "")
TABLE = ToolTable.load()
TOOLS = [row.name for row in TABLE.rows()]


def server_name() -> str:
    """How `/mcp` and the hook input name a server that a plugin ships."""
    return f"plugin:{MANIFEST['name']}:{SERVER_KEY}"


def tool_prefix() -> str:
    """The scoped name, with every character outside `A-Za-z0-9_-` written as `_`."""
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server_name()) + "__"


class TestEntry:
    def test_the_plugin_ships_one_server_and_it_is_called_fal(self) -> None:
        assert list(SERVERS) == ["fal"]

    def test_the_server_is_the_relay_over_http_with_no_credential(self) -> None:
        assert SERVERS[SERVER_KEY] == {"type": "http", "url": "https://mcp.fal.ai/mcp-relay"}

    @pytest.mark.parametrize("field", ["headers", "headersHelper"])
    def test_no_configured_authorization_stands_in_the_way_of_the_sign_in(self, field: str) -> None:
        # A refused configured header counts as a failed connection, never as a sign-in.
        assert field not in SERVERS[SERVER_KEY]


class TestSettings:
    def test_the_manifest_asks_the_user_for_no_key(self) -> None:
        assert "userConfig" not in MANIFEST

    @pytest.mark.parametrize(
        "name", [".mcp.json", ".claude-plugin/plugin.json", "hooks/hooks.json"]
    )
    def test_nothing_refers_to_a_setting_that_the_manifest_does_not_declare(
        self, name: str
    ) -> None:
        # `claude plugin validate` rejects a reference to an undeclared option.
        assert "${user_config." not in (PLUGIN / name).read_text(encoding="utf-8")


class TestGuardCoverage:
    def test_the_prefix_the_other_tests_build_names_on_is_the_one_claude_code_gives(self) -> None:
        assert tool_prefix() == FAL_PREFIX

    def test_the_server_name_the_other_tests_put_in_hook_inputs_is_the_one_claude_code_gives(
        self,
    ) -> None:
        assert server_name() == FAL_SERVER["name"]

    @pytest.mark.parametrize("event", TOOL_EVENTS)
    @pytest.mark.parametrize("tool", TOOLS)
    def test_every_tool_of_the_server_reaches_the_guard_on_every_event(
        self, event: str, tool: str
    ) -> None:
        assert re.search(HOOKS[event][0]["matcher"], tool_prefix() + tool)

    @pytest.mark.parametrize("tool", TOOLS)
    def test_the_guard_knows_every_tool_under_the_name_claude_code_gives_it(
        self, tool: str
    ) -> None:
        found = TABLE.lookup(tool_prefix() + tool)

        assert found is not None
        assert found.name == tool

    def test_there_is_a_matcher_on_the_three_events_of_a_tool_call(self) -> None:
        assert sorted(TOOL_EVENTS) == ["PostToolUse", "PostToolUseFailure", "PreToolUse"]
