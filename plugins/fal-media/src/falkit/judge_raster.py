"""Every frame of a take shrunk to a small grey picture, each with its true time in the take."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from statistics import median

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.text import clipped, quoted
from falkit.validate import require_whole

LOG = logging.getLogger(__name__)

# `n: 12 pts: 12000 pts_time:0.5` is what ffmpeg's showinfo filter logs for each frame it passes.
_SHOWINFO = re.compile(r"\bn:\s*(\d+)\s+pts:\s*\S+\s+pts_time:\s*(\S+)")
_RASTER_NAME = "raster.gray"
# Else ffmpeg repeats or drops frames to keep a constant rate, and a repeat reads as a freeze.
_KEEP_EVERY_FRAME = ("-fps_mode", "passthrough")


class RasterError(FalError):
    """ffmpeg could not hand over the frames of a take, or handed over something else."""


@dataclass(frozen=True)
class Frame:
    """One frame: `number` counts from 1, `seconds` from the first frame of the take."""

    number: int
    seconds: float
    pixels: bytes

    @property
    def luma(self) -> float:
        """The mean grey of the whole frame, 0 for black to 255 for white."""
        return sum(self.pixels) / len(self.pixels)


@dataclass(frozen=True)
class Raster:
    """The frames of a take in the order they are shown."""

    frames: tuple[Frame, ...]

    @property
    def fps(self) -> float | None:
        """The mean rate from the first frame to the last; None for a single frame."""
        if len(self.frames) < 2:
            return None
        span = self.frames[-1].seconds - self.frames[0].seconds
        return (len(self.frames) - 1) / span if span > 0 else None

    @property
    def duration_s(self) -> float:
        """From the first frame to the end of the last, which lasts as long as a typical one."""
        times = [frame.seconds for frame in self.frames]
        gaps = [after - before for before, after in pairwise(times)]
        return times[-1] + (median(gaps) if gaps else 0.0)


def _command(video: Path, target: Path, width: int, height: int) -> list[str]:
    return [
        FFMPEG,
        *["-nostdin", "-nostats", "-v", "info", "-protocol_whitelist", "file"],
        *["-i", str(video), "-map", "0:v:0", "-an", "-sn", "-dn"],
        *["-vf", f"scale={width}:{height}:flags=area,format=gray,showinfo"],
        *_KEEP_EVERY_FRAME,
        *["-f", "rawvideo", "-y", str(target)],
    ]


def _times(stderr: str) -> list[float]:
    """The presentation time of each frame, in the order ffmpeg passed them on."""
    found: list[float] = []
    for line in stderr.splitlines():
        match = _SHOWINFO.search(line)
        if match is None:
            continue
        try:
            seconds = float(match[2])
        except ValueError:
            seconds = math.nan
        if not math.isfinite(seconds):
            raise RasterError(f"ffmpeg gave frame {match[1]} no time ({quoted(match[2])})")
        found.append(seconds)
    return found


def _frames(data: bytes, times: list[float], size: int) -> tuple[Frame, ...]:
    if size <= 0 or len(data) % size:
        raise RasterError(f"ffmpeg wrote {len(data)} bytes, which is not a whole number of frames")
    count = len(data) // size
    if count != len(times):
        raise RasterError(f"ffmpeg wrote {count} frames but timed {len(times)}")
    if count == 0:
        raise RasterError("ffmpeg decoded no frame of the take")
    if any(after < before for before, after in pairwise(times)):
        raise RasterError("the frame times of the take run backwards")
    start = times[0]
    return tuple(
        Frame(
            number + 1, round(times[number] - start, 6), data[number * size : (number + 1) * size]
        )
        for number in range(count)
    )


def decode_raster(video: Path, runner: ProcessRunner, width: int, height: int) -> Raster:
    """Every frame of the take's first video stream at `width` x `height`, grey, with its time."""
    if not isinstance(video, Path) or not video.is_file():
        raise ValueError(f"video must be a file, got {quoted(video)}")
    require_whole(width, "width", least=1)
    require_whole(height, "height", least=1)
    with tempfile.TemporaryDirectory(prefix="falkit-scan-") as folder:
        target = Path(folder) / _RASTER_NAME
        done = runner.run(_command(video, target, width, height), SCAN_TIMEOUT_SECONDS)
        if done.returncode != 0:
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            raise RasterError(f"ffmpeg could not decode {quoted(video.name)}: {reason}")
        try:
            data = target.read_bytes()
        except FileNotFoundError as error:
            raise RasterError("ffmpeg finished but left no frames") from error
    frames = _frames(data, _times(done.stderr), width * height)
    LOG.info("%s: %d frames shrunk to %dx%d", video.name, len(frames), width, height)
    return Raster(frames)
