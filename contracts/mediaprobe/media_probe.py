"""The length of a sound file as ffprobe measures it, the one program the plugin runs.

The source lives in contracts/mediaprobe/. Each plugin that measures media holds a copy under its
package; `tools/sync_contracts.py` keeps them identical. Edit the source, never a copy.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Protocol

from .mediarun import ToolError, ToolOutput, run_tool, stderr_tail
from .text import clipped

LOG = logging.getLogger(__name__)

PROBE_TIMEOUT_S = 30.0

_SHOWN = 80


class UnreadableMedia(Exception):
    """ffprobe ran but the file gave it no length; the words follow the name of the file."""


class ProbeUnavailable(Exception):
    """The measuring could not be done at all: ffprobe is missing, does not start or is too slow."""


class DurationProbe(Protocol):
    def __call__(self, path: Path) -> float:
        """The length of the file in seconds; raises `UnreadableMedia` or `ProbeUnavailable`."""


def run_probe(command: list[str], timeout_s: float) -> ToolOutput:
    """What the program printed; a missing or slow program is `ProbeUnavailable`, a failing one
    `UnreadableMedia`."""
    LOG.debug("measuring with %s", command[0])
    try:
        return run_tool(command, timeout_s)
    except ToolError as error:
        if error.kind != "exit":
            LOG.warning("%s", error)
            raise ProbeUnavailable(str(error)) from error
        reason = clipped(stderr_tail(error.stderr) or f"exit code {error.returncode}", _SHOWN)
        raise UnreadableMedia(f"cannot be read by {error.program}: {reason}") from error


def ffprobe_duration(path: Path) -> float:
    """The length ffprobe reads from the container of the file, in seconds."""
    # `-i` takes the name as its value, so a name that starts with a dash is no option.
    command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0"]
    command += ["-i", str(path)]
    return _length(run_probe(command, PROBE_TIMEOUT_S).stdout_text)


def _length(printed: str) -> float:
    first = clipped(printed.strip().split("\n", 1)[0], _SHOWN)
    try:
        length = float(first)
    except ValueError as error:
        raise UnreadableMedia(
            f"has no length for ffprobe to print (it printed {first!r})"
        ) from error
    if not math.isfinite(length) or length <= 0:
        raise UnreadableMedia(f"has no length above 0 for ffprobe to print (it printed {first!r})")
    return length
