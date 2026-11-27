"""Frames of a picture file by number as 8-bit RGB, read from an ffmpeg pipe one frame at a time,
each under a time limit, so a stalled decode ends instead of holding a check."""

from __future__ import annotations

import logging
import subprocess
import tempfile
import threading
from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

import numpy as np
import numpy.typing as npt

from dvrkit.errors import ResolveError
from dvrkit.ffmpeg_pipe import Spawn, Spawned, Timers, complaint, kill_after
from dvrkit.frame_match import frame_filter
from dvrkit.validate import require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

Rgb = npt.NDArray[np.uint8]

RGB_CHANNELS = 3
# Resolve's ProRes masters are limited-range Rec.709 and RGB is full range by definition, so only
# the input is spelled out. Measured 2026-11-19 on 2 clips: a bt601 master reads within 1.3 RGB
# levels, a full-range render 7 to 9 off (clipped share 0.6 to 6.4 percent), so it is misjudged.
TO_RGB = "scale=in_color_matrix=bt709:in_range=tv,format=rgb24"
# Policy, not a measurement: a frame of a short master takes seconds, so a silent minute is a hang.
FRAME_TIMEOUT_S = 60.0


class FrameReadError(ResolveError):
    """Frames of a file could not be read; the checks that need them are not made."""


@dataclass(frozen=True)
class Shape:
    """The size a picture is read at: as decoded, or as ffmpeg filters make it once it is RGB."""

    width: int
    height: int
    filters: str = ""

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            require_whole(getattr(self, name), f"the picture {name}", least=1)
        if self.filters:
            require_text(self.filters, "the shape filters")


class FfmpegFrames:
    """Decodes with ffmpeg through a pipe and ends it once the last wanted frame is read."""

    def __init__(
        self,
        spawn: Spawn = subprocess.Popen,
        timer: Timers = threading.Timer,
        frame_timeout_s: float = FRAME_TIMEOUT_S,
    ) -> None:
        if not callable(spawn) or not callable(timer):
            raise ValueError("spawn and timer must be callable")
        self._spawn = spawn
        self._timer = timer
        self._timeout = require_positive(frame_timeout_s, "the frame time limit in seconds")

    @contextmanager
    def frames(
        self, path: Path, shape: Shape, numbers: Iterable[int]
    ) -> Iterator[Iterator[tuple[int, Rgb]]]:
        """Exactly these frames, once each and in the order of the file, as `shape` has them;
        without filters, its size must be the size the file decodes at."""
        if not isinstance(path, Path):
            raise ValueError(f"the path must be a Path, got {path!r}")
        if not isinstance(shape, Shape):
            raise ValueError(f"the shape must be a Shape, got {shape!r}")
        size = (shape.width, shape.height)
        wanted = _frame_numbers(numbers)
        LOG.info("reading %d frame(s) of %s at %dx%d", len(wanted), path.name, *size)
        # A pipe nobody reads while the frames are read fills up and blocks ffmpeg for good.
        with (
            tempfile.TemporaryFile() as complaints,
            self._start(_frames_command(path, wanted, shape), path, complaints) as process,
        ):
            try:
                yield self._read(path, process, complaints, wanted, size)
            finally:
                # Nothing after the last wanted frame is needed, so ffmpeg is not left decoding it.
                process.kill()

    def _start(
        self, command: list[str], path: Path, complaints: IO[bytes]
    ) -> AbstractContextManager[Spawned]:
        try:
            return self._spawn(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=complaints,
            )
        except OSError as error:
            raise FrameReadError(f"cannot start ffmpeg for {path.name}: {error}") from error

    def _read(
        self,
        path: Path,
        process: Spawned,
        complaints: IO[bytes],
        wanted: list[int],
        size: tuple[int, int],
    ) -> Iterator[tuple[int, Rgb]]:
        stream = process.stdout
        if stream is None:
            raise FrameReadError(f"ffmpeg gave no output stream for {path.name}")
        width, height = size
        frame_bytes = width * height * RGB_CHANNELS
        for done, number in enumerate(wanted):
            with kill_after(process, self._timeout, self._timer) as expired:
                raw = stream.read(frame_bytes)
            if expired.is_set():
                raise FrameReadError(
                    f"ffmpeg gave no frame within {self._timeout:g} s for {path.name}"
                )
            if len(raw) < frame_bytes:
                raise FrameReadError(
                    f"{path.name} gave {done} of the {len(wanted)} frames asked for at "
                    f"{width}x{height}: {self._reason(process, complaints)}"
                )
            yield number, np.frombuffer(raw, dtype=np.uint8).reshape(height, width, RGB_CHANNELS)

    def _reason(self, process: Spawned, complaints: IO[bytes]) -> str:
        # The stream ends before ffmpeg has exited, so its complaint is waited for.
        try:
            process.wait(timeout=self._timeout)
        except subprocess.TimeoutExpired:
            LOG.warning("ffmpeg did not exit after its stream ended")
        return complaint(complaints) or "no reason from ffmpeg"


def _frame_numbers(numbers: Iterable[int]) -> list[int]:
    try:
        listed = list(numbers)
    except TypeError:
        raise ValueError(
            f"frame numbers must be a list of whole numbers, got {numbers!r}"
        ) from None
    frame_filter(listed)  # refuses an empty list and anything but whole numbers of 0 or more
    return sorted({int(number) for number in listed})


def _frames_command(path: Path, wanted: list[int], shape: Shape) -> list[str]:
    # The shape works on RGB, where an odd size or offset needs no chroma rounding.
    shaped = f",{shape.filters},format=rgb24" if shape.filters else ""
    chain = f"{frame_filter(wanted)},{TO_RGB}{shaped}"
    options = ["-map", "0:v:0", "-vf", chain, "-f", "rawvideo", "-"]
    return ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), *options]
