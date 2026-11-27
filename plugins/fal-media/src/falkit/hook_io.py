"""What a Claude Code hook gets on stdin and what it may answer on stdout."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from falkit.strict_json import loads_strict
from falkit.text import clipped, quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# A hook input is a tool call and its result; far above this is not one, and is not read on.
MAX_INPUT_CHARS = 2_000_000
# Exit code 2 blocks the call, and Claude Code hands stderr to the agent as the reason.
EXIT_BLOCK = 2
MAX_REASON = 800
# Claude Code saves context over 10,000 characters to a file and shows a preview; stay well below.
MAX_CONTEXT = 8_000
CONTEXT_CUT = "\n...[fal-media context cut]"

Decision = Literal["allow", "deny", "ask"]
HookEvent = Literal["PreToolUse", "PostToolUse", "PostToolUseFailure"]

# The matcher of hooks.json: a server whose name holds `fal` as a word, e.g. fal, fal-ai,
# plugin_fal-media_fal. A name like falcon or fallback has the letters but not the word.
FAL_TOOL_PATTERN = r"^mcp__(?:[A-Za-z0-9]+[-_])*[Ff][Aa][Ll](?:[-_][A-Za-z0-9]+)*__"
_FAL_TOOL = re.compile(FAL_TOOL_PATTERN)
_WORD = re.compile(r"[A-Za-z0-9]+")


class HookInputError(ValueError):
    """The input is not a hook payload the guard can judge."""


@dataclass(frozen=True)
class ToolCall:
    """The call a hook is about: which tool, with what input, from which server and place."""

    tool_name: str
    tool_use_id: str
    tool_input: Mapping[str, object]
    cwd: str | None = None
    session_id: str | None = None
    permission_mode: str | None = None
    server_name: str | None = None

    @property
    def is_fal(self) -> bool:
        """A name that looks like a fal server's, or a server that calls itself one, is ours."""
        if _FAL_TOOL.match(self.tool_name):
            return True
        words = _WORD.findall(self.server_name or "")
        return any(word.lower() == "fal" for word in words)


@dataclass(frozen=True)
class HookPayload:
    """One hook input: the event, the call, and the result or the error that came back."""

    event: HookEvent
    call: ToolCall
    response: object = None
    error: str | None = None
    is_interrupt: bool = False
    duration_ms: float | None = None


@dataclass(frozen=True)
class HookResult:
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class SessionEnd:
    """What a SessionEnd hook is told: which session ended, and how (clear, resume, logout, ...)."""

    session_id: str
    reason: str | None = None

    def __post_init__(self) -> None:
        if not self.session_id.strip():
            raise ValueError("a session end needs the id of the session that ended")


@dataclass(frozen=True)
class SessionStart:
    """What a SessionStart hook is told: why the session started and the folder it works in."""

    source: str | None = None
    cwd: str | None = None
    session_id: str | None = None


def _read_object(raw: str, event: str) -> dict[str, object]:
    """The JSON object of a hook input, checked to be about the event the hook was started for."""
    if len(raw) > MAX_INPUT_CHARS:
        raise HookInputError(f"the hook input is longer than {MAX_INPUT_CHARS} characters")
    try:
        data = loads_strict(raw)
    except ValueError as error:
        raise HookInputError(f"the hook input is not valid JSON: {clipped(str(error))}") from error
    if not isinstance(data, dict):
        raise HookInputError(f"the hook input must be a JSON object, not {type(data).__name__}")
    named = data.get("hook_event_name")
    if named is not None and named != event:
        raise HookInputError(f"expected a {event} input, got the event {quoted(named)}")
    return data


def parse_session_end(raw: str) -> SessionEnd:
    """Reads the input of a SessionEnd hook; with no session id there is nothing to free."""
    data = _read_object(raw, "SessionEnd")
    return SessionEnd(session_id=_required(data, "session_id"), reason=_text(data.get("reason")))


def parse_session_start(raw: str) -> SessionStart:
    """Reads the input of a SessionStart hook; a field that is missing or not text stays None."""
    data = _read_object(raw, "SessionStart")
    return SessionStart(
        source=_text(data.get("source")),
        cwd=_text(data.get("cwd")),
        session_id=_text(data.get("session_id")),
    )


def parse_payload(raw: str, event: HookEvent) -> HookPayload:
    """Reads the JSON Claude Code sends; anything unreadable raises HookInputError."""
    data = _read_object(raw, event)
    arguments = data.get("tool_input")
    server = data.get("mcp_server")
    call = ToolCall(
        tool_name=_required(data, "tool_name"),
        tool_use_id=_required(data, "tool_use_id"),
        tool_input=arguments if isinstance(arguments, dict) else {},
        cwd=_text(data.get("cwd")),
        session_id=_text(data.get("session_id")),
        permission_mode=_text(data.get("permission_mode")),
        server_name=_text(server.get("name")) if isinstance(server, dict) else None,
    )
    duration = data.get("duration_ms")
    return HookPayload(
        event=event,
        call=call,
        response=data.get("tool_response"),
        error=_text(data.get("error")),
        is_interrupt=data.get("is_interrupt") is True,
        duration_ms=float(duration) if is_number(duration) else None,
    )


def decision_json(decision: Decision, reason: str) -> str:
    """The stdout that makes Claude Code allow the call, stop it, or ask the user."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": clipped(reason, MAX_REASON),
        }
    }
    return json.dumps(output, ensure_ascii=True, separators=(",", ":"))


def context_json(text: str) -> str:
    """The stdout that hands Claude the text of a SessionStart hook as context, cut to the cap."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("the context of a session start needs text")
    if len(text) > MAX_CONTEXT:
        text = text[: MAX_CONTEXT - len(CONTEXT_CUT)] + CONTEXT_CUT
    output = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}
    return json.dumps(output, ensure_ascii=True, separators=(",", ":"))


def _required(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HookInputError(f"the hook input has no {key}")
    return value


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
