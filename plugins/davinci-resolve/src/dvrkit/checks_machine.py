"""Judgements about the machine around Resolve: its process, ports, dialogs, disk and tools."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from dvrkit.host import Listener, Process, Tool, describe_pids
from dvrkit.readings import Reading, Unread
from dvrkit.report import Check, Level, worst
from dvrkit.sizes import GIB

SCRIPT_PORT = 1144
RESOLVE_PORTS = (SCRIPT_PORT, 15000, 49152)
WARN_FREE = 20 * GIB
FAIL_FREE = 5 * GIB
# Hook entries with onFailure "block" arrived in this release; older ones let a failed guard pass.
MIN_CLAUDE = (2, 1, 295)
REQUIRED_TOOLS = ("ffmpeg", "ffprobe")
_NUMBERS = re.compile(r"\d+(?:\.\d+)+")


def judge_process(processes: Reading[list[Process]], scripting_answers: bool) -> Check:
    if isinstance(processes, Unread):
        return Check("process", Level.WARN, f"cannot list processes: {processes.problem}")
    if processes.value:
        return Check("process", Level.OK, f"Resolve is running ({describe_pids(processes.value)})")
    if scripting_answers:
        return Check(
            "process",
            Level.WARN,
            "no process runs from a bin/resolve path, yet scripting answers "
            "(an install path with a space is not recognised)",
        )
    return Check(
        "process",
        Level.FAIL,
        "Resolve is not running",
        fix="ask the user to start it; after a crash, dvr-doctor recover starts it again",
    )


def judge_ports(listeners: Reading[list[Listener]], resolve_running: bool) -> Check:
    if isinstance(listeners, Unread):
        return Check("ports", Level.WARN, f"cannot list sockets: {listeners.problem}")
    ours = [
        socket
        for socket in listeners.value
        if socket.port in RESOLVE_PORTS and socket.maybe_resolves
    ]
    if not any(socket.port == SCRIPT_PORT for socket in ours):
        if not resolve_running:
            return Check("ports", Level.SKIP, "Resolve is not running")
        return Check(
            "ports",
            Level.FAIL,
            f"nothing listens on port {SCRIPT_PORT}, so scripting cannot connect",
            fix="ask the user to set External scripting using to Local or Network "
            "(Preferences > System > General)",
        )
    exposed = sorted({f"{socket.address}:{socket.port}" for socket in ours if socket.exposed})
    if exposed:
        return Check(
            "ports",
            Level.WARN,
            f"Resolve's script ports listen beyond this machine ({', '.join(exposed)}): "
            "anyone who can reach them can run code in Resolve",
            fix="set External scripting using to Local and check again; Local is not proof of "
            "isolation (trap python-script-server-open-port), so firewall the ports "
            "on a shared network",
        )
    return Check("ports", Level.OK, f"the script server on port {SCRIPT_PORT} listens on loopback")


def judge_dialog(dialog: Reading[bool]) -> Check:
    if isinstance(dialog, Unread):
        return Check(
            "dialog",
            Level.WARN,
            f"{dialog.problem}; a frozen Resolve would look like a quiet one",
            fix="run from the desktop session with DISPLAY set and install xwininfo "
            "(package x11-utils)",
        )
    if dialog.value:
        return Check(
            "dialog",
            Level.FAIL,
            "a blocking dialog is open in Resolve: every scripting call hangs until a person "
            "dismisses it",
            fix="ask the user to dismiss it; do not retry in a loop",
        )
    return Check("dialog", Level.OK, "no blocking dialog")


def judge_disk(free: Mapping[Path, Reading[int]]) -> Check:
    if not free:
        return Check("disk", Level.SKIP, "no folder to measure: the config could not be read")
    levels: list[Level] = []
    pieces: list[str] = []
    for folder, reading in free.items():
        if isinstance(reading, Unread):
            levels.append(Level.WARN)
            pieces.append(f"{folder}: {reading.problem}")
            continue
        levels.append(_disk_level(reading.value))
        pieces.append(f"{folder}: {reading.value / GIB:.1f} GiB free")
    level = worst(levels)
    fix = (
        None
        if level is Level.OK
        else "free space before rendering; removing old files is the user's job"
    )
    return Check("disk", level, "; ".join(pieces), fix=fix)


def _disk_level(free_bytes: int) -> Level:
    if free_bytes < FAIL_FREE:
        return Level.FAIL
    return Level.WARN if free_bytes < WARN_FREE else Level.OK


def judge_tools(tools: Mapping[str, Tool | None]) -> Check:
    found: list[str] = []
    problems: list[tuple[Level, str]] = []
    for name in REQUIRED_TOOLS:
        tool = tools.get(name)
        if tool is None:
            problems.append((Level.FAIL, f"{name} is not installed"))
        else:
            found.append(_label(tool))
    if tools.get("xwininfo") is None:
        problems.append(
            (Level.WARN, "xwininfo is missing (package x11-utils): no dialog detection")
        )
    if tools.get("jq") is None:
        problems.append((Level.WARN, "jq is missing: the guard starts Python for every Bash call"))
    problems += _claude_problems(tools.get("claude"))
    if not problems:
        return Check("tools", Level.OK, ", ".join(found))
    missing = [name for name in REQUIRED_TOOLS if tools.get(name) is None]
    fix = "install ffmpeg, which provides ffmpeg and ffprobe" if missing else None
    return Check(
        "tools", worst(level for level, _ in problems), "; ".join(m for _, m in problems), fix
    )


def _claude_problems(tool: Tool | None) -> list[tuple[Level, str]]:
    if tool is None:
        return [(Level.WARN, "claude is not on PATH, so its version cannot be checked")]
    version = _version_numbers(tool)
    if version is None:
        return [(Level.WARN, "the version of claude could not be read")]
    if version < MIN_CLAUDE:
        shown = ".".join(str(part) for part in version)
        needed = ".".join(str(part) for part in MIN_CLAUDE)
        message = f"Claude Code {shown} is older than {needed}: a failed guard hook may not block"
        return [(Level.WARN, message)]
    return []


def _dotted(tool: Tool) -> str | None:
    """The first dotted number of the version line, such as `6.1.1`."""
    found = _NUMBERS.search(tool.version or "")
    return found.group(0) if found else None


def _version_numbers(tool: Tool) -> tuple[int, ...] | None:
    dotted = _dotted(tool)
    return tuple(int(part) for part in dotted.split(".")) if dotted else None


def _label(tool: Tool) -> str:
    dotted = _dotted(tool)
    return f"{tool.name} {dotted}" if dotted else tool.name
