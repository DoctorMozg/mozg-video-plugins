"""Runs an external program and hands back what it wrote; every failure is a ResolveError."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from dvrkit.errors import ResolveError
from dvrkit.mediarun import ToolError, run_tool, stderr_tail
from dvrkit.validate import require_positive

Runner = Callable[..., "subprocess.CompletedProcess[str]"]
BytesRunner = Callable[..., "subprocess.CompletedProcess[bytes]"]

DEFAULT_TIMEOUT = 5.0
# A failure message keeps the last lines of stderr: the cause is at the end, not in the progress.
REASON_LINES = 3


class CommandError(ResolveError):
    """A program could not run or exited with an error; `ran` tells the two apart."""

    def __init__(self, program: str, problem: str, ran: bool) -> None:
        super().__init__(f"{program} {problem}")
        self.program = program
        self.ran = ran


@dataclass(frozen=True)
class Captured:
    """What a program wrote: stdout as bytes, since it may be video, and stderr as text."""

    stdout: bytes
    stderr: str


def run_text(
    argv: Sequence[str], timeout: float = DEFAULT_TIMEOUT, run: Runner = subprocess.run
) -> str:
    """The program's stdout; a failure says which program broke and why."""
    program = _checked(argv, timeout)
    try:
        # Window titles and process names are not always ASCII (Cyrillic here): decode leniently.
        return run(
            tuple(argv),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise _command_error(program, error) from error


def run_captured(
    argv: Sequence[str], timeout: float, run: BytesRunner = subprocess.run
) -> Captured:
    """Like `run_text` for programs that print binary data; the time limit is always asked for."""
    program = _checked(argv, timeout)
    try:
        done = run_tool(argv, timeout, run=run)
    except ToolError as error:
        raise _tool_failure(program, error) from error.__cause__
    return Captured(done.stdout, done.stderr_text)


def run_with_closed_stdin(
    argv: Sequence[str], *, capture_output: bool, timeout: float, check: bool
) -> subprocess.CompletedProcess[bytes]:
    """subprocess.run that gives the program no input, so ffmpeg cannot wait for a keypress."""
    return subprocess.run(
        argv,
        capture_output=capture_output,
        timeout=timeout,
        check=check,
        stdin=subprocess.DEVNULL,
    )


def _tool_failure(program: str, error: ToolError) -> CommandError:
    if error.kind == "exit":
        reason = stderr_tail(error.stderr) or f"exit code {error.returncode}"
        return CommandError(program, f"failed ({reason})", ran=True)
    return CommandError(program, f"could not run ({error.__cause__ or error.problem})", ran=False)


def _checked(argv: Sequence[str], timeout: float) -> str:
    if not argv:
        raise ValueError("the command must not be empty")
    require_positive(timeout, "timeout")
    return argv[0]


def _as_text(written: bytes | str | None) -> str:
    if isinstance(written, bytes):
        return written.decode("utf-8", errors="replace")
    return written or ""


def _command_error(program: str, error: Exception) -> CommandError:
    if isinstance(error, subprocess.CalledProcessError):
        lines = [line.strip() for line in _as_text(error.stderr).splitlines() if line.strip()]
        reason = " | ".join(lines[-REASON_LINES:]) or f"exit code {error.returncode}"
        return CommandError(program, f"failed ({reason})", ran=True)
    return CommandError(program, f"could not run ({error})", ran=False)
