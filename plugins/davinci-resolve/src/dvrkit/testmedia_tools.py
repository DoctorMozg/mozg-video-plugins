"""Runs ffmpeg and ffprobe for dvr-testmedia; a failure is reported in terms of the file at hand."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence

from dvrkit.commands import BytesRunner, Captured, CommandError, run_captured
from dvrkit.report import clipped
from dvrkit.testmedia_kinds import ClipError
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)


def run_media_tool(argv: Sequence[str], timeout: float, run: BytesRunner, task: str) -> Captured:
    """Runs the program in `argv`; `task` (for example "read a.mp4") completes a failure message."""
    require_text(task, "task")
    try:
        return run_captured(argv, timeout, run)
    except CommandError as error:
        program = argv[0]
        LOG.warning("%s could not %s: %s", program, task, error)
        if isinstance(error.__cause__, subprocess.TimeoutExpired):
            raise ClipError(f"{program} took longer than {timeout:g} s to {task}") from error
        raise ClipError(f"{program} could not {task}: {clipped(str(error))}") from error
