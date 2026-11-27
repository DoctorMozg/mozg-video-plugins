"""The longest stretch of a clip where the picture does not change, by ffmpeg freezedetect."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from dvrkit.mediarun import ToolError, run_tool

logger = logging.getLogger(__name__)

# Measured on 320x240 24 fps lavfi clips: a held second read 1.04 s, a held 5 frames 0.25 s, and a
# pan of 6 px/s stretches of up to 0.21 s from whole-pixel steps (-50 dB read that pan as 0.67 s).
# On 150 local real takes (2026-11-19) one read 0.71 s and five 0.25 to 0.42 s, none a second.
NOISE = "-60dB"
MIN_STRETCH_S = 0.1
DEFAULT_TIMEOUT_S = 120.0

_START = re.compile(r"freeze_start: ([0-9.]+)")
_DURATION = re.compile(r"freeze_duration: ([0-9.]+)")


def longest_hold(report: str, clip_s: float | None) -> float:
    """The longest freeze in ffmpeg's report; one that never ends runs to the clip's end."""
    longest = 0.0
    open_at: float | None = None
    for line in report.splitlines():
        start, length = _START.search(line), _DURATION.search(line)
        if start is not None:
            open_at = float(start.group(1))
        elif length is not None:
            longest = max(longest, float(length.group(1)))
            open_at = None
    if open_at is not None and clip_s is not None:
        longest = max(longest, clip_s - open_at)
    return longest


class FreezeReader:
    """Decodes a clip's picture once and reports how long its longest held stretch runs."""

    def __init__(self, ffmpeg: str = "ffmpeg", timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        self._ffmpeg = ffmpeg
        self._timeout_s = timeout_s

    def longest_hold_s(self, path: Path, clip_s: float | None) -> float | None:
        """Seconds of the longest held stretch; None when ffmpeg could not read the clip."""
        argv = [self._ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-protocol_whitelist", "file"]
        argv += ["-i", str(path.absolute()), "-map", "0:v:0", "-an"]
        argv += ["-vf", f"freezedetect=n={NOISE}:d={MIN_STRETCH_S}", "-f", "null", "-"]
        try:
            done = run_tool(argv, self._timeout_s)
        except ToolError as error:
            logger.warning("held stretches of %s were not read: %s", path.name, error)
            return None
        held = longest_hold(done.stderr_text, clip_s)
        logger.debug("%s holds one picture for at most %.3f s", path.name, held)
        return held
