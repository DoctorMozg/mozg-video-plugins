"""Hand-built stream-json events, shaped like the ones Claude Code 2.1.311 wrote in the probes."""

from __future__ import annotations

import json
from collections.abc import Sequence

from live_claude.stub_server import TOOL_NAMES

Json = dict[str, object]

SERVER = "plugin:fal-media:fal"
PREFIX = "mcp__plugin_fal-media_fal__"
BUILTIN_PLUGINS = ("cc-plugin-agents-md", "cc-plugin-plugin-authoring")
SESSION_ID = "14689211-38a3-41e7-b6e4-f3a9f2a490ef"

STUB_TOOLS = tuple(PREFIX + name for name in TOOL_NAMES)
# Fields of the real init event that say who the user is or where they work.
ACCOUNT_FIELDS: Json = {
    "session_id": SESSION_ID,
    "cwd": "/home/someone/work",
    "uuid": "0f0f0f0f-0000-4000-8000-000000000000",
    "memory_paths": {"auto": "/home/someone/.claude/memory"},
    "account": {"email": "someone@example.com"},
}


def init_event(
    tools: Sequence[str] = STUB_TOOLS,
    servers: Sequence[tuple[str, str]] = ((SERVER, "connected"),),
    plugins: Sequence[str] = ("fal-media", *BUILTIN_PLUGINS),
    key_source: str = "ANTHROPIC_API_KEY",
) -> Json:
    return {
        "type": "system",
        "subtype": "init",
        "claude_code_version": "2.1.311",
        "model": "claude-haiku-5-5",
        "permissionMode": "default",
        "apiKeySource": key_source,
        "tools": list(tools),
        "mcp_servers": [{"name": name, "status": status} for name, status in servers],
        "plugins": [{"name": name, "path": f"/plugins/{name}"} for name in plugins],
        "plugin_errors": [],
        "skills": [],
        "agents": ["general-purpose"],
        "slash_commands": [],
        "capabilities": ["interrupt_receipt_v1"],
        **ACCOUNT_FIELDS,
    }


def tool_use_event(use_id: str, short_name: str, arguments: Json) -> Json:
    block: Json = {
        "type": "tool_use",
        "id": use_id,
        "name": PREFIX + short_name,
        "input": arguments,
    }
    return {"type": "assistant", "message": {"role": "assistant", "content": [block]}}


def tool_result_event(
    use_id: str, text: str, is_error: bool = False, as_blocks: bool = False
) -> Json:
    content: object = [{"type": "text", "text": text}] if as_blocks else text
    block: Json = {"type": "tool_result", "tool_use_id": use_id, "content": content}
    if is_error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}}


def lines_of(*events: Json) -> tuple[str, ...]:
    """Events as the lines a session prints."""
    return tuple(json.dumps(event) for event in events)


def clean_session(key_source: str = "none", cost: float = 0.004) -> tuple[str, ...]:
    """The lines of a session that made one free call and ended well."""
    return lines_of(
        init_event(key_source=key_source),
        tool_use_event("t1", "search_models", {"query": "video"}),
        tool_result_event("t1", "{}"),
        result_event(cost, 2),
    )


def decision_output(decision: str, reason: str = "because") -> str:
    """What the guard prints to Claude Code for a PreToolUse call."""
    body = {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }
    return json.dumps({"hookSpecificOutput": body}, separators=(",", ":"))


def hook_event(
    event: str,
    short_name: str,
    stdout: str = "",
    exit_code: int | None = 0,
    outcome: str = "success",
    stderr: str = "",
) -> Json:
    row: Json = {
        "type": "system",
        "subtype": "hook_response",
        "hook_name": f"{event}:{PREFIX}{short_name}",
        "hook_event": event,
        "output": stdout or stderr,
        "stdout": stdout,
        "stderr": stderr,
        "outcome": outcome,
        "session_id": SESSION_ID,
    }
    if exit_code is not None:
        row["exit_code"] = exit_code
    return row


def denied_event(
    use_id: str, short_name: str, message: str = "Permission for this tool use was denied."
) -> Json:
    return {
        "type": "system",
        "subtype": "permission_denied",
        "tool_name": PREFIX + short_name,
        "tool_use_id": use_id,
        "decision_reason_type": "asyncAgent",
        "decision_reason": "no approval surface in this session; permission request denied",
        "message": message,
    }


def result_event(
    cost: float = 0.001,
    turns: int = 2,
    denied: Sequence[str] = (),
    subtype: str = "success",
) -> Json:
    denials = [
        {"tool_name": PREFIX + name, "tool_use_id": "x", "tool_input": {}} for name in denied
    ]
    return {
        "type": "result",
        "subtype": subtype,
        "is_error": subtype != "success",
        "total_cost_usd": cost,
        "num_turns": turns,
        "result": "DONE",
        "permission_denials": denials,
    }
