"""Starts `claude -p` in a scrubbed environment and reads its stream until the end or a breach."""

from __future__ import annotations

import logging
import os
import pwd
import re
import signal
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.config import LOGIN_HOME_VARIABLE
from live_claude.session_events import Init, Json, Session, parse_line, storable
from live_claude.spend_book import MAX_RUN_USD
from live_claude.stub_server import TOOL_NAMES

LOG = logging.getLogger(__name__)

MODEL = "haiku"
RUN_TIMEOUT_SECONDS = 300.0
KILL_GRACE_SECONDS = 5.0
MAX_TURNS = 8
PLUGIN_NAME = "fal-media"
# Claude Code 2.1.311 always loads two native plugins of its own; they add no tool or server.
BUILTIN_PLUGIN_PREFIX = "cc-plugin-"
# How Claude Code names the server of the plugin copy; a run that shows another name is a finding.
FAL_SERVER = "plugin:fal-media:fal"
ALLOWED_SERVERS = (FAL_SERVER,)
# EndConversation stays while any tool exists and only ends the session (docs, 2026-10-28).
HARMLESS_BUILTINS = frozenset({"EndConversation"})

# The nested session starts from nothing but these, so no variable of the session that runs the
# tests (CLAUDECODE, CLAUDE_CODE_*, ANTHROPIC_*) reaches it.
KEPT_ENVIRONMENT = ("PATH", "LANG", "LC_ALL", "TERM", "USER", "LOGNAME", "TMPDIR")
SESSION_ENVIRONMENT = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    "ENABLE_TOOL_SEARCH": "false",
    "MCP_CONNECTION_NONBLOCKING": "0",
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
}
FAKE_API_KEY = "sk-ant-api03-fake-key-for-the-local-stand-in"
SCRIPTED_KEY_SOURCE = "ANTHROPIC_API_KEY"

SYSTEM_PROMPT = (
    "AUTOMATED HOOK TEST HARNESS. Nobody reads your messages. Make exactly the tool calls the user "
    "message lists, each once, with the arguments given. If a call is refused, blocked or needs "
    "approval, do not retry it and do not try another way. Then answer with the single word DONE."
)
# Flags that cut the session down to the stub's tools; the run proves it from the init event.
ISOLATION_FLAGS: tuple[str, ...] = (
    "--restricted",
    "--tools",
    "",
    "--disable-slash-commands",
    "--no-chrome",
    "--permission-prompts",
    "none",
    "--no-session-persistence",
    "--settings",
    '{"disableClaudeAiConnectors": true}',
)


def real_home() -> Path:
    """The login home of the user: the suite's fixtures point $HOME at a throwaway folder."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def session_env(
    fal_home: Path, api_url: str | None = None, parent: Mapping[str, str] | None = None
) -> dict[str, str]:
    """The environment of the nested session; with `api_url` it talks to the local stand-in."""
    source = os.environ if parent is None else parent
    environment = {name: source[name] for name in KEPT_ENVIRONMENT if name in source}
    environment["HOME"] = str(real_home())
    environment.update(SESSION_ENVIRONMENT)
    environment["FAL_MEDIA_HOME"] = str(fal_home)
    # The plugin's hooks record their data home under this, not under the account's real HOME.
    environment[LOGIN_HOME_VARIABLE] = str(fal_home / "login")
    if api_url is not None:
        environment["ANTHROPIC_BASE_URL"] = api_url
        environment["ANTHROPIC_API_KEY"] = FAKE_API_KEY
    return environment


def claude_argv(
    claude: Path,
    prompt: str,
    plugin_dir: Path,
    debug_file: Path,
    isolation: Sequence[str] = ISOLATION_FLAGS,
    max_turns: int = MAX_TURNS,
    system_prompt: str = SYSTEM_PROMPT,
) -> list[str]:
    """The command line of one run. The prompt comes first so no list-valued flag can take it."""
    return [
        str(claude),
        "-p",
        prompt,
        "--model",
        MODEL,
        "--max-budget-usd",
        str(MAX_RUN_USD),
        "--max-turns",
        str(max_turns),
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-hook-events",
        "--plugin-dir",
        str(plugin_dir),
        "--system-prompt",
        system_prompt,
        "--debug-file",
        str(debug_file),
        *isolation,
    ]


def mcp_prefix(server_name: str) -> str:
    """The prefix Claude Code gives the tools of an MCP server, e.g. mcp__plugin_fal-media_fal__."""
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server_name) + "__"


def isolation_problems(init: Init) -> list[str]:
    """Everything in the session at start that is not the stub's plugin; empty means isolated."""
    problems = [f"plugin error: {error}" for error in init.plugin_errors]
    foreign_plugins = [
        name
        for name in init.plugins
        if name != PLUGIN_NAME and not name.startswith(BUILTIN_PLUGIN_PREFIX)
    ]
    if PLUGIN_NAME not in init.plugins or foreign_plugins:
        problems.append(f"plugins are {list(init.plugins)}, not {PLUGIN_NAME!r} and built-ins")
    foreign_servers = [s.name for s in init.servers if s.name not in ALLOWED_SERVERS]
    if foreign_servers:
        problems.append(f"servers that are not the stub's: {foreign_servers}")
    foreign_tools = sorted(set(init.tools) - _stub_tools() - HARMLESS_BUILTINS)
    if foreign_tools:
        problems.append(f"tools that are not the stub's: {foreign_tools}")
    return problems


def completeness_problems(init: Init) -> list[str]:
    """What the init event lacks of the stub: it may have been sent before the server connected."""
    problems = [f"server {s.name!r} is {s.status}" for s in init.servers if s.status != "connected"]
    missing = sorted(_stub_tools() - set(init.tools))
    if not init.servers:
        problems.append("no MCP server is listed")
    if missing:
        problems.append(f"{len(missing)} stub tools are not listed yet, e.g. {missing[0]}")
    return problems


def key_problems(init: Init, scripted: bool) -> list[str]:
    """A local stand-in must get the dummy key, never the stored login of the user."""
    if scripted and init.api_key_source != SCRIPTED_KEY_SOURCE:
        return [f"apiKeySource is {init.api_key_source!r}, so the login could reach the stand-in"]
    return []


def _stub_tools() -> set[str]:
    return {mcp_prefix(server) + name for server in ALLOWED_SERVERS for name in TOOL_NAMES}


@dataclass(frozen=True)
class Driven:
    """What came of one process: the session it reported and how it ended."""

    session: Session
    events: list[Json]
    exit_code: int | None
    timed_out: bool
    breach: list[str]


def drive(
    argv: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
    stderr_path: Path,
    on_init: Callable[[Init], list[str]] = isolation_problems,
    timeout: float = RUN_TIMEOUT_SECONDS,
) -> Driven:
    """Runs the command, keeps its events, and kills it if the init event breaks isolation."""
    session = Session()
    stored: list[Json] = []
    breach: list[str] = []
    timed_out = threading.Event()
    with (
        stderr_path.open("w", encoding="utf-8") as stderr,
        subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            start_new_session=True,
        ) as process,
    ):

        def expire() -> None:
            timed_out.set()
            _stop(process)

        watchdog = threading.Timer(timeout, expire)
        watchdog.start()
        try:
            assert process.stdout is not None
            for line in process.stdout:
                event = parse_line(line)
                if event is None:
                    continue
                session.add(event)
                kept = storable(event)
                if kept is not None:
                    stored.append(kept)
                if session.init is not None and not breach and _is_init(event):
                    breach = on_init(session.init)
                    if breach:
                        LOG.error("session stopped at its init event: %s", breach)
                        _stop(process)
                        break
        finally:
            watchdog.cancel()
            _stop(process)
    return Driven(session, stored, process.returncode, timed_out.is_set(), breach)


def _is_init(event: Mapping[str, object]) -> bool:
    return event.get("type") == "system" and event.get("subtype") == "init"


def _stop(process: subprocess.Popen[str]) -> None:
    """Ends the whole process group: Claude Code, its hooks and the stub it started."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return
    try:
        process.wait(timeout=KILL_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
