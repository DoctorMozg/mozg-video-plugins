"""The size and the length of a video as ffprobe measures them.

The source lives in contracts/mediaprobe/. Each plugin that measures media holds a copy under its
package; `tools/sync_contracts.py` keeps them identical. Edit the source, never a copy.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path

from .media_probe import PROBE_TIMEOUT_S, UnreadableMedia, run_probe
from .text import clipped

LOG = logging.getLogger(__name__)

_SHOWN = 80


@dataclass(frozen=True)
class VideoFacts:
    width: int
    height: int
    duration_s: float


def ffprobe_video(path: Path) -> VideoFacts:
    """The picture size of the first video stream and the length of the container, in seconds;
    raises `UnreadableMedia` or `ProbeUnavailable`."""
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0"]
    command += ["-show_entries", "stream=width,height:format=duration", "-of", "json"]
    command += ["-i", str(path)]
    return _facts(run_probe(command, PROBE_TIMEOUT_S).stdout_text)


def _facts(printed: str) -> VideoFacts:
    try:
        found = json.loads(printed)
        stream = found["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        duration = float(found["format"]["duration"])
    except (ValueError, KeyError, IndexError, TypeError) as error:
        shown = clipped(printed, _SHOWN)
        raise UnreadableMedia(
            f"has no video size and length for ffprobe to print (it printed {shown!r})"
        ) from error
    if not math.isfinite(duration) or duration <= 0 or width <= 0 or height <= 0:
        raise UnreadableMedia(f"has a size {width}x{height} and a length {duration:g} s")
    return VideoFacts(width, height, duration)
