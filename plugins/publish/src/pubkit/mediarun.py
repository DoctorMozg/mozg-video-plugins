"""Runs ffmpeg, ffprobe and the like with a time limit and no shell; every failure is a ToolError.

The source lives in contracts/mediarun/. Plugins install alone and cannot import each other, so each
plugin that runs these programs holds a copy under its package; `tools/sync_contracts.py` keeps them
identical. Edit the source, never a copy.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

LOG = logging.getLogger(__name__)

# The cause of an ffmpeg failure is at the end of its stderr, not in the progress before it.
TAIL_LINES = 3
LINE_CHARS = 400

Kind = Literal["missing", "timeout", "start", "exit"]
Runner = Callable[..., "subprocess.CompletedProcess[bytes]"]


class ToolError(Exception):
    """A program is missing, timed out, could not start or exited non-zero; `kind` says which."""

    def __init__(
        self,
        program: str,
        problem: str,
        *,
        kind: Kind,
        returncode: int | None = None,
        stdout: bytes = b"",
        stderr: str = "",
    ) -> None:
        super().__init__(f"{program} {problem}")
        self.program = program
        self.problem = problem
        self.kind = kind
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    @property
    def ran(self) -> bool:
        """True when the program ran to an exit; False when it never got going or was stopped."""
        return self.kind == "exit"


@dataclass(frozen=True)
class ToolOutput:
    """What a program wrote; stdout stays bytes since it may be pictures or samples."""

    stdout: bytes
    stderr: bytes

    @property
    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", errors="replace")

    @property
    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")


def stderr_tail(text: str) -> str:
    """The last few non-empty lines of `text` on one line, each cut to a bounded length."""
    lines = [line.strip()[:LINE_CHARS] for line in text.splitlines() if line.strip()]
    return " | ".join(lines[-TAIL_LINES:])


def run_tool(
    argv: Sequence[str],
    timeout_s: float,
    *,
    env: Mapping[str, str] | None = None,
    run: Runner | None = None,
) -> ToolOutput:
    """Runs `argv` without a shell and without stdin, so nothing can wait on a keypress.

    `run` stands in for subprocess.run in tests and then owns its stdin; subprocess.run is looked
    up at call time so patching it works.
    """
    if isinstance(argv, str) or not argv or not all(isinstance(arg, str) for arg in argv):
        raise ValueError(f"argv must be a non-empty list of texts, got {argv!r}")
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, int | float) or timeout_s <= 0:
        raise ValueError(f"timeout_s must be a positive number, got {timeout_s!r}")
    program = os.path.basename(argv[0])
    LOG.debug("running %s with a %g s limit", program, timeout_s)
    options: dict[str, object] = {"env": dict(env)} if env is not None else {}
    call: Runner = subprocess.run if run is None else run
    if run is None:
        options["stdin"] = subprocess.DEVNULL
    try:
        done = call(
            tuple(argv),
            capture_output=True,
            timeout=timeout_s,
            check=True,
            **options,
        )
    except FileNotFoundError as error:
        # A script whose interpreter is gone raises this too, though the script itself is found.
        if shutil.which(argv[0]) is not None:
            raise ToolError(program, f"could not be started: {error}", kind="start") from error
        raise ToolError(program, "is not on the PATH of this run", kind="missing") from error
    except subprocess.TimeoutExpired as error:
        problem = f"did not finish within {timeout_s:g} s"
        raise ToolError(program, problem, kind="timeout") from error
    except subprocess.CalledProcessError as error:
        written = _as_text(error.stderr)
        tail = stderr_tail(written) or "no message"
        problem = f"failed with exit code {error.returncode}: {tail}"
        raise ToolError(
            program,
            problem,
            kind="exit",
            returncode=error.returncode,
            stdout=_as_bytes(error.stdout),
            stderr=written,
        ) from error
    except OSError as error:
        problem = f"could not be started: {error.strerror or error}"
        raise ToolError(program, problem, kind="start") from error
    return ToolOutput(_as_bytes(done.stdout), _as_bytes(done.stderr))


def _as_text(written: bytes | str | None) -> str:
    if isinstance(written, bytes):
        return written.decode("utf-8", errors="replace")
    return written or ""


def _as_bytes(written: bytes | str | None) -> bytes:
    if isinstance(written, str):
        return written.encode("utf-8")
    return written or b""
