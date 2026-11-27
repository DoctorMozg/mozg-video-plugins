"""Reads the stream-json events of a `claude -p` session into the facts the live tests judge."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from live_claude.stub_server import clipped_arguments

Json = dict[str, object]

# The init event also carries account-level fields; only these are kept when a run is recorded.
INIT_FIELDS = (
    "claude_code_version",
    "model",
    "permissionMode",
    "apiKeySource",
    "output_style",
    "tools",
    "skills",
    "agents",
    "capabilities",
)
# Events that say something about the account or the plan, and nothing about the hooks.
DROPPED_TYPES = frozenset({"rate_limit_event", "stream_event"})
# A stored text is cut here: a 100 kB base64 argument would otherwise be written four times.
STORED_STRING_LIMIT = 4000


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _dicts(value: object) -> list[Json]:
    return [item for item in _list(value) if isinstance(item, dict)]


def _names(value: object) -> tuple[str, ...]:
    """Names from a list of objects with a name, or from a list of names as the run stores it."""
    return tuple(
        item if isinstance(item, str) else str(item.get("name", ""))
        for item in _list(value)
        if isinstance(item, str | dict)
    )


def _as_text(item: object) -> str:
    return item if isinstance(item, str) else json.dumps(item, sort_keys=True)


def _text_of(content: object) -> str:
    """The text of a tool result, whether Claude Code gave a string or a list of blocks."""
    if isinstance(content, str):
        return content
    return "\n".join(str(block.get("text", "")) for block in _dicts(content))


@dataclass(frozen=True)
class Server:
    name: str
    status: str


@dataclass(frozen=True)
class Init:
    """What the session said it has at start: the tools, servers and plugins it can use."""

    tools: tuple[str, ...]
    servers: tuple[Server, ...]
    plugins: tuple[str, ...]
    plugin_errors: tuple[str, ...]
    version: str
    api_key_source: str
    commands: int
    raw: Json = field(repr=False, compare=False)

    @classmethod
    def of(cls, event: Mapping[str, object]) -> Init:
        raw = dict(event)
        servers = tuple(
            Server(str(item.get("name", "")), str(item.get("status", "")))
            for item in _dicts(raw.get("mcp_servers"))
        )
        errors = tuple(
            _as_text(item)
            for item in _list(raw.get("plugin_errors"))
            if isinstance(item, str | dict)
        )
        # A stored init holds the count of the commands, a live one the list.
        stored_count = raw.get("slash_commands")
        commands = stored_count if isinstance(stored_count, int) else len(_list(stored_count))
        return cls(
            tools=tuple(str(tool) for tool in _list(raw.get("tools"))),
            servers=servers,
            plugins=_names(raw.get("plugins")),
            plugin_errors=errors,
            version=str(raw.get("claude_code_version", "")),
            api_key_source=str(raw.get("apiKeySource", "")),
            commands=commands,
            raw=raw,
        )

    def sanitized(self) -> Json:
        """The event cut down to names and versions, safe to keep in a run folder."""
        kept: Json = {name: self.raw[name] for name in INIT_FIELDS if name in self.raw}
        kept["mcp_servers"] = [{"name": s.name, "status": s.status} for s in self.servers]
        kept["plugins"] = list(self.plugins)
        kept["plugin_errors"] = list(self.plugin_errors)
        kept["slash_commands"] = self.commands
        return kept


@dataclass(frozen=True)
class ToolUse:
    id: str
    name: str
    arguments: Mapping[str, object]

    @property
    def short_name(self) -> str:
        return self.name.rsplit("__", 1)[-1]


@dataclass(frozen=True)
class ToolResult:
    tool_use_id: str
    is_error: bool
    text: str


@dataclass(frozen=True)
class HookRun:
    """One hook command as Claude Code ran it: for which event and tool, and how it ended."""

    event: str
    name: str
    outcome: str
    exit_code: int | None
    stdout: str
    stderr: str

    @property
    def tool(self) -> str:
        """The short name of the tool the hook ran for: the part of the name after the last __."""
        return self.name.rsplit("__", 1)[-1]

    @property
    def decision(self) -> str | None:
        """The permission decision a PreToolUse hook printed, if it printed one."""
        return self._answer("permissionDecision")

    @property
    def reason(self) -> str | None:
        return self._answer("permissionDecisionReason")

    def _answer(self, name: str) -> str | None:
        try:
            document = json.loads(self.stdout)
        except ValueError:
            return None
        answer = document.get("hookSpecificOutput") if isinstance(document, dict) else None
        value = answer.get(name) if isinstance(answer, dict) else None
        return value if isinstance(value, str) else None


@dataclass(frozen=True)
class Denial:
    """A call Claude Code refused for want of someone to approve it, as its own event says."""

    tool_use_id: str
    tool: str
    reason_type: str
    message: str


@dataclass(frozen=True)
class Outcome:
    """The result event: how the session ended, what it cost and which calls were refused."""

    subtype: str
    is_error: bool
    cost_usd: float
    turns: int
    denied_tools: tuple[str, ...]
    text: str


@dataclass
class Session:
    """Everything one `claude -p` run reported, filled in event by event."""

    init: Init | None = None
    tool_uses: list[ToolUse] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    hooks: list[HookRun] = field(default_factory=list)
    denials: list[Denial] = field(default_factory=list)
    outcome: Outcome | None = None
    seen: Counter[str] = field(default_factory=Counter)

    @classmethod
    def from_events(cls, events: Iterable[Mapping[str, object]]) -> Session:
        session = cls()
        for event in events:
            session.add(event)
        return session

    def add(self, event: Mapping[str, object]) -> None:
        kind = str(event.get("type"))
        subtype = str(event.get("subtype", ""))
        self.seen[f"{kind}/{subtype}" if subtype else kind] += 1
        if kind == "system":
            self._system(subtype, event)
        elif kind == "assistant":
            self._assistant(event)
        elif kind == "user":
            self._user(event)
        elif kind == "result":
            self._result(event)

    def uses_of(self, short_name: str) -> list[ToolUse]:
        return [use for use in self.tool_uses if use.short_name == short_name]

    def result_of(self, use: ToolUse) -> ToolResult | None:
        return next((r for r in self.tool_results if r.tool_use_id == use.id), None)

    def hooks_of(self, event: str, short_name: str | None = None) -> list[HookRun]:
        """The runs of a hook event, or only those for one tool."""
        runs = [run for run in self.hooks if run.event == event]
        return runs if short_name is None else [r for r in runs if r.tool == short_name]

    def denial_of(self, use: ToolUse) -> Denial | None:
        return next((d for d in self.denials if d.tool_use_id == use.id), None)

    def _system(self, subtype: str, event: Mapping[str, object]) -> None:
        if subtype == "init":
            self.init = Init.of(event)
        elif subtype == "hook_response":
            exit_code = event.get("exit_code")
            self.hooks.append(
                HookRun(
                    event=str(event.get("hook_event", "")),
                    name=str(event.get("hook_name", "")),
                    outcome=str(event.get("outcome", "")),
                    exit_code=exit_code if isinstance(exit_code, int) else None,
                    stdout=str(event.get("stdout", "")),
                    stderr=str(event.get("stderr", "")),
                )
            )
        elif subtype == "permission_denied":
            self.denials.append(
                Denial(
                    tool_use_id=str(event.get("tool_use_id", "")),
                    tool=str(event.get("tool_name", "")).rsplit("__", 1)[-1],
                    reason_type=str(event.get("decision_reason_type", "")),
                    message=str(event.get("message", "")),
                )
            )

    def _assistant(self, event: Mapping[str, object]) -> None:
        message = event.get("message")
        for block in _dicts(message.get("content") if isinstance(message, dict) else None):
            if block.get("type") == "tool_use":
                arguments = block.get("input")
                self.tool_uses.append(
                    ToolUse(
                        str(block.get("id", "")),
                        str(block.get("name", "")),
                        arguments if isinstance(arguments, dict) else {},
                    )
                )

    def _user(self, event: Mapping[str, object]) -> None:
        message = event.get("message")
        for block in _dicts(message.get("content") if isinstance(message, dict) else None):
            if block.get("type") == "tool_result":
                self.tool_results.append(
                    ToolResult(
                        str(block.get("tool_use_id", "")),
                        block.get("is_error") is True,
                        _text_of(block.get("content")),
                    )
                )

    def _result(self, event: Mapping[str, object]) -> None:
        cost = event.get("total_cost_usd")
        turns = event.get("num_turns")
        denied = tuple(
            str(item.get("tool_name", "")) for item in _dicts(event.get("permission_denials"))
        )
        self.outcome = Outcome(
            subtype=str(event.get("subtype", "")),
            is_error=event.get("is_error") is True,
            cost_usd=float(cost) if isinstance(cost, int | float) else 0.0,
            turns=turns if isinstance(turns, int) else 0,
            denied_tools=denied,
            text=str(event.get("result", "")),
        )


def parse_line(line: str) -> Json | None:
    """One stdout line of the session as an event; a line that is not a JSON object is None."""
    try:
        document = json.loads(line)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def storable(event: Mapping[str, object]) -> Json | None:
    """The event as a run folder keeps it: no account fields, long texts cut, None if dropped."""
    if event.get("type") in DROPPED_TYPES:
        return None
    if event.get("type") == "system" and event.get("subtype") == "init":
        return {"type": "system", "subtype": "init", **Init.of(event).sanitized()}
    clipped = clipped_arguments(dict(event), STORED_STRING_LIMIT)
    return clipped if isinstance(clipped, dict) else None
