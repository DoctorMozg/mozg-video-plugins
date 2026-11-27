"""Cuts a box out of a picture with ffmpeg and measures a picture with ffprobe."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dramakit.errors import DramaError
from dramakit.mediarun import ToolError, run_tool
from dramakit.panel_grid import Box, PixelSize
from dramakit.text import clipped

LOG = logging.getLogger(__name__)

TOOL_TIMEOUT_S = 60.0

_SHOWN = 160


class SizeProbe(Protocol):
    def __call__(self, path: Path) -> PixelSize:
        """The size of the picture; raises `DramaError` where it cannot be measured."""


class Cropper(Protocol):
    def __call__(self, source: Path, box: Box, target: Path) -> None:
        """Writes the box of `source` as a new PNG at `target`; raises `DramaError` on failure."""


@dataclass(frozen=True)
class ImageTools:
    """The two things the crop needs from outside, so a test can stand in for the programs."""

    size: SizeProbe
    crop: Cropper


def ffprobe_size(path: Path) -> PixelSize:
    """The width and height ffprobe reads from the first video stream of the picture."""
    command = ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height"]
    command += ["-of", "csv=p=0:s=x", "-i", str(path)]
    printed = _run("ffprobe", command, f"measure {path}").strip().split("\n", 1)[0]
    width, _, height = printed.partition("x")
    if not (width.isdigit() and height.isdigit()) or int(width) < 1 or int(height) < 1:
        raise DramaError(
            f"ffprobe gave no size for {path} (it printed {clipped(printed, _SHOWN)!r})"
        )
    return PixelSize(int(width), int(height))


def ffmpeg_crop(source: Path, box: Box, target: Path) -> None:
    """Writes the box of `source` to `target` as a PNG without the metadata of the source."""
    doing = f"cut {target.name} out of {source.name}"
    # ffmpeg with -n skips an existing file and still exits 0, so the file is looked for first.
    if target.exists() or target.is_symlink():
        raise DramaError(f"cannot {doing}: {target} exists, and a crop never replaces a file")
    crop = f"crop={box.width}:{box.height}:{box.x}:{box.y}"
    # -update 1 stops a name with a percent sign from being read as a frame-number pattern.
    command = ["-nostdin", "-v", "error", "-n", "-i", str(source), "-vf", crop]
    command += ["-frames:v", "1", "-update", "1", "-map_metadata", "-1", str(target)]
    _run("ffmpeg", command, doing)
    if not target.is_file():
        raise DramaError(f"cannot {doing}: ffmpeg wrote no file")
    LOG.debug("cut %s from %s at %s", target, source, box)


FFMPEG_TOOLS = ImageTools(size=ffprobe_size, crop=ffmpeg_crop)


def _run(program: str, arguments: list[str], doing: str) -> str:
    try:
        return run_tool([program, *arguments], TOOL_TIMEOUT_S).stdout_text
    except ToolError as error:
        LOG.warning("cannot %s: %s", doing, error)
        raise DramaError(f"cannot {doing}: {error}") from error
