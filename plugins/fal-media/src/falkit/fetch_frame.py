"""The last frame of a fetched video as a PNG next to it, to start the next clip of a chain."""

from __future__ import annotations

import logging
import os
import stat
import struct
from pathlib import Path

from falkit.config import FRAME_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_files import (
    MAX_STEM_CHARS,
    Slot,
    discard_part,
    open_part,
    publish,
    reserve,
    safe_stem,
)
from falkit.fetch_probe import Probe
from falkit.fetch_process import ProcessRunner
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

FFMPEG = "ffmpeg"
FRAME_SUFFIX = ".last"
FRAME_EXTENSION = ".png"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# The signature, then the first chunk: its length, its name and the width and height it starts with.
PNG_HEADER_BYTES = 24


class FrameError(FalError):
    """A last frame that could not be taken: no picture in the file, or no picture from ffmpeg."""


def frame_stem(video: Path) -> str:
    """The video's name plus `.last`, cut so that it is still a name `reserve` accepts."""
    return safe_stem(video.stem)[: MAX_STEM_CHARS - len(FRAME_SUFFIX)] + FRAME_SUFFIX


def extract_last_frame(video: Path, probe: Probe, runner: ProcessRunner) -> Path:
    """Saves the last frame as `<name>.last.png` beside the video, never over an existing file."""
    if not isinstance(video, Path):
        raise ValueError(f"video must be a Path, got {quoted(video)}")
    if not isinstance(probe, Probe):
        raise ValueError(f"probe must be a Probe, got {quoted(probe)}")
    source = Path(os.path.abspath(video))
    if not source.is_file():
        raise _refusal(f"{quoted(source.name)} is not a file, so it has no last frame")
    if not probe.has_video or not probe.width or not probe.height:
        raise _refusal(f"{quoted(source.name)} holds no picture, so it has no last frame")
    slot = reserve(source.parent, frame_stem(source), FRAME_EXTENSION)
    # The name is claimed with an exclusive create, so a second run fails here and touches nothing.
    with open_part(slot):
        pass
    try:
        _run_ffmpeg(source, slot, runner)
        width, height = _check_picture(slot.part, probe)
        final = publish(slot)
    except BaseException:
        discard_part(slot)
        raise
    LOG.info("last frame of %s kept as %s (%dx%d)", source.name, final.name, width, height)
    return final


def _refusal(message: str) -> FrameError:
    LOG.warning("%s", message)
    return FrameError(message)


def _command(source: Path, part: Path) -> list[str]:
    # An absolute path cannot be read as an option or as a protocol such as `pipe:`.
    return [
        FFMPEG,
        *["-nostdin", "-v", "error", "-protocol_whitelist", "file"],
        *["-sseof", "-1", "-i", str(source)],
        *["-an", "-c:v", "png", "-f", "image2", "-update", "1", "-y", str(part)],
    ]


def _run_ffmpeg(source: Path, slot: Slot, runner: ProcessRunner) -> None:
    done = runner.run(_command(source, slot.part), FRAME_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise _refusal(f"ffmpeg took no last frame from {quoted(source.name)}: {reason}")


def _check_picture(part: Path, probe: Probe) -> tuple[int, int]:
    """The size of the PNG ffmpeg wrote, which must be the video's own (or turned, for a phone)."""
    try:
        status = part.lstat()
    except FileNotFoundError as error:
        raise _refusal("ffmpeg finished but left no picture") from error
    if not stat.S_ISREG(status.st_mode) or status.st_size == 0:
        raise _refusal("ffmpeg finished but left no picture file")
    size = _png_size(part)
    wanted = {(probe.width, probe.height), (probe.height, probe.width)}
    if size not in wanted:
        raise _refusal(
            f"the last frame is {size[0]}x{size[1]} but the video is {probe.width}x{probe.height}"
        )
    return size


def _png_size(path: Path) -> tuple[int, int]:
    try:
        with path.open("rb") as picture:
            header = picture.read(PNG_HEADER_BYTES)
    except OSError as error:
        raise _refusal(f"the last frame cannot be read: {error.strerror or error}") from error
    if len(header) < PNG_HEADER_BYTES or not header.startswith(PNG_SIGNATURE):
        raise _refusal("ffmpeg's output is not a PNG picture")
    if header[12:16] != b"IHDR":
        raise _refusal("ffmpeg's output is not a PNG picture: its first chunk is not IHDR")
    width, height = struct.unpack(">II", header[16:PNG_HEADER_BYTES])
    return width, height
