"""The frame a take opens on, chosen in the video of an earlier take: at a second, and not black."""

from __future__ import annotations

import logging
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from falkit.errors import FalError
from falkit.fetch_process import ProcessRunner
from falkit.judge_raster import Raster, decode_raster
from falkit.media_forms import FRAME_PREFIX, seconds_text
from falkit.motion_thresholds import MotionThresholds
from falkit.text import quoted
from falkit.validate import require_non_negative, require_text, require_whole

LOG = logging.getLogger(__name__)

# A container lasts a frame more or less than it says, so a second just past the end is the last.
END_SLACK_SECONDS: Final = 0.05
# Frame times are kept to the microsecond but written to the millisecond, so one may fall short.
_TIME_SLACK: Final = 0.001


class FrameRefused(FalError):
    """A frame that is not cut: past the end of the video, or near black; the message says why."""

    def __init__(self, message: str, offer_s: float | None = None) -> None:
        super().__init__(message)
        self.offer_s = offer_s


@dataclass(frozen=True)
class PickedFrame:
    """The frame shown at the second asked for: `index` counts from 0 in the order shown."""

    index: int
    seconds: float
    luma: float


@dataclass(frozen=True)
class FrameAsked:
    """Which frame of which request's video: `seconds` count from its first frame."""

    request: str
    seconds: float

    def __post_init__(self) -> None:
        require_text(self.request, "request")
        require_non_negative(self.seconds, "seconds")

    @property
    def named(self) -> str:
        return f"the frame at {seconds_text(self.seconds)} s of request {self.request}"

    def form_at(self, seconds: float) -> str:
        return f"{FRAME_PREFIX}{self.request}:{seconds_text(seconds)}"


def pick_frame(raster: Raster, asked: FrameAsked, black_luma: float) -> PickedFrame:
    """The last frame shown at or before the second asked; FrameRefused past the end or in black."""
    if not isinstance(raster, Raster) or not raster.frames:
        raise ValueError(f"raster must be a Raster with frames, got {quoted(raster)}")
    if not isinstance(asked, FrameAsked):
        raise ValueError(f"asked must be a FrameAsked, got {quoted(asked)}")
    require_non_negative(black_luma, "black_luma")
    length = raster.duration_s
    if asked.seconds > length + END_SLACK_SECONDS:
        LOG.warning("%s is past the end of a video of %.2f s", asked.named, length)
        raise FrameRefused(f"{asked.named} cannot be cut: the video lasts {length:.2f} s")
    times = [frame.seconds for frame in raster.frames]
    index = max(bisect_right(times, asked.seconds + _TIME_SLACK) - 1, 0)
    frame = raster.frames[index]
    if frame.luma >= black_luma:
        LOG.debug("%s is frame %d, mean grey %.1f", asked.named, index, frame.luma)
        return PickedFrame(index, frame.seconds, frame.luma)
    raise _dark(raster, asked, index, black_luma)


def _dark(raster: Raster, asked: FrameAsked, index: int, black_luma: float) -> FrameRefused:
    """The refusal of a near-black frame, offering the last bright one before it."""
    frame = raster.frames[index]
    said = (
        f"{asked.named} is near black (mean grey {frame.luma:.1f} of 255, below {black_luma:g}), "
        "and a take that opens on it opens on black"
    )
    bright = next(
        (each for each in reversed(raster.frames[:index]) if each.luma >= black_luma), None
    )
    if bright is None:
        LOG.warning("%s is near black, and so is every frame before it", asked.named)
        return FrameRefused(f"{said}; no frame before it is bright either")
    LOG.warning("%s is near black; the last bright frame is at %.3f s", asked.named, bright.seconds)
    offer = seconds_text(bright.seconds)
    return FrameRefused(
        f"{said}: the last bright frame before it is at {offer} s, so move the out point there "
        f"and write {asked.form_at(bright.seconds)}",
        bright.seconds,
    )


class FrameChooser(Protocol):
    """What finds the frame to cut in a video; `FramePicker` decodes it with ffmpeg."""

    def pick(self, video: Path, asked: FrameAsked) -> PickedFrame: ...


class FramePicker:
    """Shrinks every frame as the scan does, then picks; the scan's black level is the limit."""

    def __init__(self, runner: ProcessRunner) -> None:
        self._runner = runner

    def pick(self, video: Path, asked: FrameAsked) -> PickedFrame:
        # Last frames of 57 stored takes read 11.7 to 172 of 255 against the level of 6
        # (2026-11-19); no take in the sample ended in a fade, so a faded end is UNTESTED.
        limits = MotionThresholds.load()
        raster = decode_raster(video, self._runner, limits.raster_width, limits.raster_height)
        return pick_frame(raster, asked, limits.black_luma)


def frame_args(source: Path, index: int, out: Path) -> list[str]:
    """ffmpeg's arguments for frame `index` of the first video stream as a PNG with no tags."""
    require_whole(index, "index")
    # Frames are counted as the scan decoded them, every one kept, so the index names the same one.
    return [
        *("-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file"),
        *("-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn"),
        *("-vf", f"select=eq(n\\,{index})", "-fps_mode", "passthrough", "-frames:v", "1"),
        *("-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact"),
        *("-c:v", "png", "-update", "1", "-f", "image2", str(out)),
    ]
