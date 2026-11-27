"""The doctor's look at the machine: Python, Claude Code, the media tools and a key variable."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.doctor_finding import Finding, fail, ok, warn
from falkit.fetch_process import ProcessRunner, ToolError
from falkit.text import clipped

LOG = logging.getLogger(__name__)

MIN_PYTHON = (3, 11)
# The first version with `onFailure`, on which the guard hook relies to block when it breaks.
MIN_CLAUDE = (2, 1, 295)
CLAUDE = "claude"
KEY_VARIABLE = "FAL_KEY"
VERSION_TIMEOUT_SECONDS = 10.0
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_SHOWN_CHARS = 100


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def python_finding(version: tuple[int, int, int]) -> Finding:
    if version[:2] < MIN_PYTHON:
        return fail(
            "python",
            f"Python {_dotted(version)} is older than {_dotted(MIN_PYTHON)}",
            f"install Python {_dotted(MIN_PYTHON)} or newer and put it first on PATH as python3; "
            "the hooks start as python3",
        )
    return ok("python", f"Python {_dotted(version)}")


def claude_finding(runner: ProcessRunner) -> Finding:
    """Reads `claude --version`: a version that cannot be read warns, an old one fails."""
    needed = f"the guard needs Claude Code {_dotted(MIN_CLAUDE)} or newer"
    try:
        done = runner.run([CLAUDE, "--version"], VERSION_TIMEOUT_SECONDS)
    except ToolError as error:
        LOG.info("claude --version could not be run: %s", error)
        return warn(
            "claude",
            f"cannot read the version of Claude Code: {clipped(str(error), _SHOWN_CHARS)}",
            f"{needed}; run `claude --version` yourself to check",
        )
    found = _VERSION.search(done.stdout)
    if done.returncode != 0 or found is None:
        LOG.info("claude --version gave status %d and no version", done.returncode)
        printed = clipped(done.stdout or done.stderr, _SHOWN_CHARS) or f"status {done.returncode}"
        return warn(
            "claude",
            f"cannot read the version of Claude Code: {printed}",
            f"{needed}; run `claude --version` yourself to check",
        )
    version = tuple(int(part) for part in found.groups())
    if version < MIN_CLAUDE:
        return fail(
            "claude",
            f"Claude Code {_dotted(version)} is older than {_dotted(MIN_CLAUDE)}",
            f"{needed}; update it with `claude update`",
        )
    return ok("claude", f"Claude Code {_dotted(version)}")


def program_finding(runner: ProcessRunner, name: str, *, needed: bool, reason: str) -> Finding:
    """Runs `name -version`; a missing tool fails the check when `needed`, else it only warns."""
    problem = fail if needed else warn
    install = f"install FFmpeg with your package manager; it provides {name}. {reason}"
    try:
        done = runner.run([name, "-version"], PROBE_TIMEOUT_SECONDS)
    except ToolError as error:
        LOG.info("%s could not be run: %s", name, error)
        return problem(name, clipped(str(error), _SHOWN_CHARS), install)
    if done.returncode != 0:
        why = clipped(done.stderr, _SHOWN_CHARS) or f"exit status {done.returncode}"
        return problem(name, f"{name} does not run: {why}", install)
    first_line = clipped(done.stdout.splitlines()[0] if done.stdout.strip() else "", _SHOWN_CHARS)
    return ok(name, first_line or f"{name} runs")


def key_finding(env: Mapping[str, str]) -> Finding:
    """Never repeats the key: only whether the variable holds anything is told."""
    if env.get(KEY_VARIABLE, "").strip():
        return warn(
            "key",
            f"{KEY_VARIABLE} is set in the environment (the value is not shown)",
            f"unset {KEY_VARIABLE}: every Bash command of a session can read it, and the "
            "plugin's MCP server takes no key",
        )
    return ok("key", f"{KEY_VARIABLE} is not in the environment; the sign-in shows in /mcp")
