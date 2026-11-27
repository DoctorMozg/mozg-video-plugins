"""Hook payloads for the tests: the probe's real ones, and fal-shaped ones built on their frame."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from fal_model_docs import document, fact_entry
from fal_price_docs import chars_facts, seedance_facts
from falkit.hook_io import ToolCall
from falkit.models import Models

if TYPE_CHECKING:
    from falkit.hook_pre import PreGuard

PAYLOADS = Path(__file__).resolve().parent / "payloads"
FAL_SERVER = {"name": "plugin:fal-media:fal", "source": "plugin"}
FAL_PREFIX = "mcp__plugin_fal-media_fal__"

EVENT_NAMES = {"pre": "PreToolUse", "post": "PostToolUse", "fail": "PostToolUseFailure"}
# The session that the calls of the tests belong to.
SESSION_ID = "sess-1"

# Builds a guard that believes it is a given day, over the toy models or the ones passed.
GuardOn = Callable[..., "PreGuard"]

# Names that the matcher of hooks.json must catch, and names it must leave alone.
FAL_TOOL_NAMES = [
    "mcp__plugin_fal-media_fal__run_model",
    "mcp__fal__run_model",
    "mcp__fal-ai__submit_job",
    "mcp__fal_ai__check_job",
    "mcp__FAL__run_model",
    "mcp__Fal-MCP__run_model",
    "mcp__ai-fal__run_model",
    "mcp__my-fal-server__run_model",
    "mcp__plugin_other_fal__upload_file",
    "mcp__plugin_fal-copy_fal-relay__submit_job",
    "mcp__fal__",
    "mcp__fal__a__b",
    "mcp__fal-ai-server__run_model",
    "mcp__fal-platform__get_usage",
    "mcp__fal-platform__invoke_operation",
]
OTHER_TOOL_NAMES = [
    "mcp__plugin_linear_linear__save_issue",
    "mcp__claude_ai_Gmail__send_message",
    "mcp__claude_ai_Crypto_com__authenticate",
    "mcp__davinci_resolve__run_script",
    "mcp__github__create_issue",
    "mcp__falcon__run_model",
    "mcp__fallback__run_model",
    "mcp__plugin_falcon_x__run_model",
    "mcp__fal2__run_model",
    "mcp__ofal__run_model",
    "mcp__other__fal__run_model",
    "mcp__plugin_x_y__fal",
    "mcp_fal__run_model",
    "xmcp__fal__run_model",
    "fal__run_model",
    "Bash",
    "run_model",
    "",
]


def real_payload(name: str) -> str:
    """The text of a payload recorded from Claude Code 2.1.302, with its paths scrubbed."""
    return (PAYLOADS / name).read_text(encoding="utf-8")


def fal_payload(
    mode: str,
    tool: str,
    tool_input: Mapping[str, object] | None = None,
    tool_use_id: str = "toolu_1",
    **extra: object,
) -> dict[str, object]:
    """A payload of the fal server's tool, in the frame of a recorded one."""
    frame = json.loads(real_payload("pre_text_tool.json"))
    frame.update(
        hook_event_name=EVENT_NAMES[mode],
        tool_name=FAL_PREFIX + tool,
        tool_input={} if tool_input is None else tool_input,
        tool_use_id=tool_use_id,
        mcp_server=FAL_SERVER,
    )
    frame.update(extra)
    return dict(frame)


def session_end_payload(
    session_id: str = SESSION_ID, reason: str | None = "other"
) -> dict[str, object]:
    """A SessionEnd input as the public hooks reference shows it; none was recorded from a run."""
    frame: dict[str, object] = {
        "session_id": session_id,
        "transcript_path": "/home/user/.claude/projects/p/transcript.jsonl",
        "cwd": "/home/user/project",
        "hook_event_name": "SessionEnd",
    }
    if reason is not None:
        frame["reason"] = reason
    return frame


def session_start_payload(
    source: str | None = "compact", cwd: str | None = "/home/user/project"
) -> dict[str, object]:
    """A SessionStart input as the public hooks reference shows it; none was recorded from a run."""
    frame: dict[str, object] = {
        "session_id": SESSION_ID,
        "transcript_path": "/home/user/.claude/projects/p/transcript.jsonl",
        "hook_event_name": "SessionStart",
    }
    if source is not None:
        frame["source"] = source
    if cwd is not None:
        frame["cwd"] = cwd
    return frame


def encoded(payload: dict[str, object]) -> str:
    return json.dumps(payload)


TODAY = date(2026, 10, 24)
VIDEO = "toy/video"
SPEECH = "toy/speech"


def toy_models(verified: Mapping[str, str] | None = None) -> Models:
    """A video endpoint that only submit_job may start, at $0.50 a second, and a speech one.

    `verified` gives the day a fact was last checked, by fact name; the rest are fresh.
    """
    dates = verified or {}

    def entry(
        kind: str, pricing: str, endpoint: str, sync_ok: bool, facts: dict[str, object]
    ) -> dict[str, object]:
        return {
            "kind": kind,
            "pricing": pricing,
            "endpoints": {endpoint: {"sync_ok": sync_ok}},
            "facts": {
                name: fact_entry(value=value, verified_on=dates.get(name, "2026-10-24"))
                for name, value in facts.items()
            },
        }

    return Models.parse(
        document(
            models={
                "toy-video": entry("video", "seedance", VIDEO, False, seedance_facts()),
                "toy-speech": entry("speech", "per_1000_chars", SPEECH, True, chars_facts()),
            }
        )
    )


def tool_call(
    tool: str,
    tool_input: dict[str, object] | None = None,
    tool_use_id: str = "toolu_1",
) -> ToolCall:
    """A call to a tool of the fal server, as the Pre hook receives it."""
    return ToolCall(
        tool_name=FAL_PREFIX + tool,
        tool_use_id=tool_use_id,
        tool_input={} if tool_input is None else tool_input,
        cwd="/home/user/project",
        session_id=SESSION_ID,
        permission_mode="default",
        server_name="plugin:fal-media:fal",
    )


def input_of(call: ToolCall) -> dict[str, object]:
    """The `input` object of a billable call."""
    payload = call.tool_input["input"]
    assert isinstance(payload, dict)
    return payload


def video_call(
    tool: str = "submit_job", tool_use_id: str = "toolu_1", **fields: object
) -> ToolCall:
    """A 4 s clip at 720p: $2.00 by the toy rates, $2.10 as the worst case."""
    payload: dict[str, object] = {"prompt": "a quiet street", "duration": 4, "resolution": "720p"}
    payload.update(fields)
    return tool_call(tool, {"endpoint_id": VIDEO, "input": payload}, tool_use_id)


def speech_call(
    tool: str = "run_model", tool_use_id: str = "toolu_1", **fields: object
) -> ToolCall:
    """1000 characters of speech: $0.10 by the toy rates, $0.105 as the worst case."""
    payload: dict[str, object] = {"text": "x" * 1000}
    payload.update(fields)
    return tool_call(tool, {"endpoint_id": SPEECH, "input": payload}, tool_use_id)
