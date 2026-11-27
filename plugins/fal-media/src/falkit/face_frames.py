"""The frames faces are looked for in: a still whole, a take sampled through ffmpeg, in colour."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from collections.abc import Generator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.text import clipped, quoted
from falkit.validate import require_positive, require_whole

LOG = logging.getLogger(__name__)

# Two samples a second: a face that turns or changes within half a second is a fault anyway.
FACE_STEP_S = 0.5
# Native size up to full HD, so a small face in a wide shot keeps the pixels a detector needs.
FACE_MAX_SIDE = 1920
CHANNELS = 3
# `n: 3 pts: 6144 pts_time:0.5 ... s:1920x1080` is what ffmpeg's showinfo logs for each frame.
_SHOWINFO = re.compile(r"\bn:\s*(\d+)\s+pts:\s*\S+\s+pts_time:\s*(\S+).*?\bs:(\d+)x(\d+)")
_FRAMES_NAME = "frames.bgr"
# A frame time a hair under a tick still counts as on it.
_TICK_SLACK = 0.001


class FrameError(FalError):
    """ffmpeg could not hand over the frames of a file, or handed over something else."""


@dataclass(frozen=True)
class ColourFrame:
    """One frame as BGR bytes, row by row as OpenCV takes them; `seconds` from the first frame."""

    seconds: float
    width: int
    height: int
    pixels: bytes


@dataclass(frozen=True)
class _Shown:
    seconds: float
    width: int
    height: int


def _filters(step_s: float | None, max_side: int) -> str:
    # Shrink only: a size given in pixels would also blow a small still up.
    scale = (
        f"scale='min(iw,{max_side})':'min(ih,{max_side})'"
        ":force_original_aspect_ratio=decrease:force_divisible_by=2"
    )
    chain = [scale, "format=bgr24", "showinfo"]
    if step_s is not None:
        # The first frame of each step: true frame times that never drift from the ticks.
        rate = f"{1 / step_s:g}"
        now = f"floor(t*{rate}+{_TICK_SLACK})"
        before = f"floor(prev_selected_t*{rate}+{_TICK_SLACK})"
        chain.insert(0, f"select='isnan(prev_selected_t)+gt({now},{before})'")
    return ",".join(chain)


def _command(file: Path, target: Path, step_s: float | None, max_side: int) -> list[str]:
    return [
        FFMPEG,
        *["-nostdin", "-nostats", "-v", "info", "-protocol_whitelist", "file"],
        *["-i", str(file), "-map", "0:v:0", "-an", "-sn", "-dn"],
        *["-vf", _filters(step_s, max_side)],
        # Else ffmpeg repeats frames to keep a constant rate.
        *["-fps_mode", "passthrough"],
        *["-f", "rawvideo", "-y", str(target)],
    ]


def _shown(stderr: str) -> list[_Shown]:
    found: list[_Shown] = []
    for line in stderr.splitlines():
        match = _SHOWINFO.search(line)
        if match is None:
            continue
        try:
            seconds = float(match[2])
        except ValueError:
            seconds = math.nan
        if not math.isfinite(seconds):
            raise FrameError(f"ffmpeg gave frame {match[1]} no time ({quoted(match[2])})")
        found.append(_Shown(seconds, int(match[3]), int(match[4])))
    return found


def _frame_bytes(shown: list[_Shown], written: int) -> int:
    """The size of one frame, once the log and the file agree on every frame."""
    if not shown:
        raise FrameError("ffmpeg decoded no frame of the file")
    sizes = {(each.width, each.height) for each in shown}
    if len(sizes) > 1:
        raise FrameError(f"the frames change size within the file: {sorted(sizes)}")
    if any(after.seconds < before.seconds for before, after in pairwise(shown)):
        raise FrameError("the frame times of the file run backwards")
    size = shown[0].width * shown[0].height * CHANNELS
    if size == 0 or written != size * len(shown):
        raise FrameError(
            f"ffmpeg wrote {written} bytes for {len(shown)} frames of "
            f"{shown[0].width}x{shown[0].height}"
        )
    return size


def face_frames(
    file: Path,
    runner: ProcessRunner,
    step_s: float | None = FACE_STEP_S,
    max_side: int = FACE_MAX_SIDE,
) -> Generator[ColourFrame]:
    """A still gives its one picture; a take its first frame, then one per step, or every frame
    when `step_s` is None. Frames are read from disk one at a time: use the iterator up."""
    if not isinstance(file, Path) or not file.is_file():
        raise ValueError(f"file must be a file, got {quoted(file)}")
    if step_s is not None:
        require_positive(step_s, "step_s")
    require_whole(max_side, "max_side", least=2)
    return _decoded(file, runner, step_s, max_side)


def _decoded(
    file: Path, runner: ProcessRunner, step_s: float | None, max_side: int
) -> Generator[ColourFrame]:
    with tempfile.TemporaryDirectory(prefix="falkit-faces-") as folder:
        target = Path(folder) / _FRAMES_NAME
        done = runner.run(_command(file, target, step_s, max_side), SCAN_TIMEOUT_SECONDS)
        if done.returncode != 0:
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            raise FrameError(f"ffmpeg could not decode {quoted(file.name)}: {reason}")
        if not target.is_file():
            raise FrameError("ffmpeg finished but left no frames")
        shown = _shown(done.stderr)
        size = _frame_bytes(shown, target.stat().st_size)
        LOG.info("%s: %d frames at %dx%d", file.name, len(shown), shown[0].width, shown[0].height)
        start = shown[0].seconds
        with target.open("rb") as stream:
            for each in shown:
                pixels = stream.read(size)
                yield ColourFrame(round(each.seconds - start, 6), each.width, each.height, pixels)
