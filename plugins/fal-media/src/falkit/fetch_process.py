"""Runs ffprobe and ffmpeg: an argument list, no shell, no input, and always a time limit."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from falkit import mediarun
from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.mediarun import run_tool
from falkit.text import clipped
from falkit.validate import require_positive

LOG = logging.getLogger(__name__)


class ToolError(FalError):
    """A media tool that could not be started or did not finish in time."""


class ToolMissingError(ToolError):
    """The media tool is not installed, which is a setup problem and not a bad file."""


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


class ProcessRunner(Protocol):
    """Starts a program and waits for it; tests hand in a fake that never starts anything."""

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        """Runs `args` and returns what it printed; raises ToolError when it cannot finish."""


class SubprocessRunner:
    """The real runner. The output is data from a file, so it is decoded without ever failing."""

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if isinstance(args, str) or not args or not all(isinstance(arg, str) for arg in args):
            raise ValueError(f"args must be a non-empty list of texts, got {args!r}")
        limit = require_positive(timeout, "timeout")
        try:
            done = run_tool(args, limit)
        except mediarun.ToolError as error:
            if error.kind == "exit":
                # Callers read the status and what was printed; a non-zero exit is an answer here.
                return ProcessResult(
                    error.returncode or 0,
                    error.stdout.decode("utf-8", errors="replace"),
                    error.stderr,
                )
            LOG.warning("%s", error)
            if error.kind == "missing":
                raise ToolMissingError(str(error)) from error
            raise ToolError(str(error)) from error
        return ProcessResult(0, done.stdout_text, done.stderr_text)


def require_tools(runner: ProcessRunner, names: Sequence[str]) -> None:
    """Finds a tool that is missing or broken before the work that needs it is started."""
    if isinstance(names, str) or not names:
        raise ValueError(f"names must be a non-empty list of tool names, got {names!r}")
    for name in names:
        done = runner.run([name, "-version"], PROBE_TIMEOUT_SECONDS)
        if done.returncode != 0:
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            raise ToolError(f"{name} does not run: {reason}")
