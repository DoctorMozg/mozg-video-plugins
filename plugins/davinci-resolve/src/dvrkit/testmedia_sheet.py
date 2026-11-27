"""The contact sheet: one labelled picture of every clip in a folder, drawn by ffmpeg alone."""

from __future__ import annotations

import logging
import struct
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from dvrkit.cli_io import part_path
from dvrkit.commands import BytesRunner
from dvrkit.report import clipped
from dvrkit.testmedia_facts import ClipFacts, read_facts
from dvrkit.testmedia_files import (
    FreeSpace,
    free_bytes,
    place_without_replacing,
    refuse_taken,
    require_room,
    require_written,
    sha256_of,
)
from dvrkit.testmedia_kinds import ClipError, require_instance
from dvrkit.testmedia_maker import CLIP_SUFFIX
from dvrkit.testmedia_recipe import (
    CAPTION_COLOUR,
    DEFAULT_FONTS,
    TITLE_COLOUR,
    FontPaths,
    TextLine,
    drawtext_filter,
)
from dvrkit.testmedia_tools import run_media_tool
from dvrkit.validate import require_whole

LOG = logging.getLogger(__name__)

SHEET_SUFFIX = ".png"
# More tiles than this cannot be read on one sheet, and ffmpeg would hold every clip open.
MAX_TILES = 40
MAX_COLUMNS = 4
# Every picture is fitted into this box, whatever its shape, so a tall clip and a wide one line up.
PICTURE_W, PICTURE_H = 180, 320
MARGIN = 8
LABEL_H = 56
TILE_W = PICTURE_W + 2 * MARGIN
TILE_H = PICTURE_H + LABEL_H + 2 * MARGIN
BACKGROUND = "0x14181F"
WARNING_COLOUR = "0xF0B27A"
# A cut-off clip decodes only part of its length, so the picture is taken early in that part.
SAMPLE_FRACTION = 0.25
# What fits in the width of a tile at the sizes of the label lines.
NAME_CHARS = 19
DETAIL_CHARS = 27
TIMEOUT_BASE_S = 30.0
TIMEOUT_PER_TILE_S = 3.0
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_HEADER_BYTES = 24


@dataclass(frozen=True)
class Grid:
    """How many tiles are laid in how many columns and rows, and where each one goes."""

    count: int

    def __post_init__(self) -> None:
        if require_whole(self.count, "tile count", 1) > MAX_TILES:
            raise ValueError(f"a sheet holds at most {MAX_TILES} tiles, got {self.count}")

    @property
    def columns(self) -> int:
        return min(self.count, MAX_COLUMNS)

    @property
    def rows(self) -> int:
        return ceil(self.count / self.columns)

    @property
    def size(self) -> tuple[int, int]:
        return self.columns * TILE_W, self.rows * TILE_H

    def position(self, index: int) -> tuple[int, int]:
        """Where the top left corner of tile `index` lies; tiles fill a row before the next one."""
        if require_whole(index, "tile index") >= self.count:
            raise ValueError(f"tile index must be below {self.count}, got {index}")
        row, column = divmod(index, self.columns)
        return column * TILE_W, row * TILE_H


@dataclass(frozen=True)
class Tile:
    """One clip on the sheet: where in it the picture is taken, and what is written under it."""

    path: Path
    sample_s: float
    lines: tuple[TextLine, ...]


@dataclass(frozen=True)
class MadeSheet:
    path: Path
    tiles: tuple[str, ...]
    dimensions: tuple[int, int]
    sha256: str
    size: int


def list_clips(folder: Path) -> list[Path]:
    """The MP4 files lying directly in `folder`, in the order of their names."""
    require_instance(folder, Path, "folder")
    if not folder.is_dir():
        raise ClipError(f"{folder} is not a folder")
    try:
        names = sorted(folder.iterdir(), key=lambda entry: entry.name)
    except OSError as error:
        raise ClipError(f"cannot read the folder {folder}: {error}") from error
    return [entry for entry in names if entry.suffix.lower() == CLIP_SUFFIX and entry.is_file()]


def sample_time(facts: ClipFacts) -> float:
    """The moment to take the picture at: a quarter of the way into what decodes."""
    require_instance(facts, ClipFacts, "facts")
    playable = facts.decoded_frames / facts.fps if facts.fps > 0 else facts.seconds
    return round(SAMPLE_FRACTION * playable, 3)


def _third_line(facts: ClipFacts) -> tuple[str, str]:
    """The last line of a label and its colour: a cut-off file outranks the sound."""
    if facts.decoded_frames < facts.frames:
        return f"cut off: {facts.decoded_frames} of {facts.frames} frames", WARNING_COLOUR
    if facts.audio is None:
        return "no sound", CAPTION_COLOUR
    sound = facts.audio
    return f"{sound.codec} {sound.rate / 1000:g} kHz {sound.channels} ch", CAPTION_COLOUR


def label_lines(name: str, facts: ClipFacts) -> tuple[TextLine, ...]:
    """The three lines under a picture: the file name, its picture facts, its sound or damage."""
    require_instance(name, str, "name")
    require_instance(facts, ClipFacts, "facts")
    top = MARGIN + PICTURE_H
    shape = f"{facts.width}x{facts.height} · {facts.fps:g} fps · {facts.seconds:.1f} s"
    last, colour = _third_line(facts)
    return (
        TextLine(clipped(name, NAME_CHARS), True, 14, top + 6, TITLE_COLOUR, 1.0),
        TextLine(clipped(shape, DETAIL_CHARS), False, 11, top + 26, CAPTION_COLOUR, 0.85),
        TextLine(clipped(last, DETAIL_CHARS), False, 11, top + 41, colour, 1.0),
    )


def tile_for(path: Path, facts: ClipFacts) -> Tile:
    """The tile of a clip; a clip without one picture that decodes cannot be shown."""
    require_instance(path, Path, "path")
    require_instance(facts, ClipFacts, "facts")
    if facts.decoded_frames == 0:
        raise ClipError(f"no picture of {clipped(repr(path.name))} decodes, so it cannot be shown")
    return Tile(path, sample_time(facts), label_lines(path.name, facts))


def _tile_graph(index: int, tile: Tile, fonts: FontPaths) -> str:
    draws = ",".join(drawtext_filter(line, fonts) for line in tile.lines)
    return (
        f"[{index}:v]trim=end_frame=1,setpts=PTS-STARTPTS"
        f",scale={PICTURE_W}:{PICTURE_H}:force_original_aspect_ratio=decrease,format=rgb24"
        f",pad={TILE_W}:{TILE_H}:{MARGIN}+({PICTURE_W}-iw)/2:{MARGIN}+({PICTURE_H}-ih)/2"
        f":color={BACKGROUND},setsar=1,{draws}[t{index}]"
    )


def sheet_graph(tiles: Sequence[Tile], fonts: FontPaths = DEFAULT_FONTS) -> str:
    """The filter graph: one chain per clip, then the chains laid out on one canvas."""
    require_instance(fonts, FontPaths, "fonts")
    grid = Grid(len(tiles))
    chains = [_tile_graph(index, tile, fonts) for index, tile in enumerate(tiles)]
    inputs = "".join(f"[t{index}]" for index in range(len(tiles)))
    if len(tiles) == 1:
        # xstack takes two inputs at least.
        return ";".join([*chains, f"{inputs}null[sheet]"])
    layout = "|".join("{}_{}".format(*grid.position(index)) for index in range(len(tiles)))
    return ";".join(
        [*chains, f"{inputs}xstack=inputs={len(tiles)}:layout={layout}:fill={BACKGROUND}[sheet]"]
    )


def sheet_command(
    tiles: Sequence[Tile], output: Path, fonts: FontPaths = DEFAULT_FONTS
) -> list[str]:
    """The ffmpeg command that draws the sheet of `tiles` into `output` as a PNG."""
    require_instance(output, Path, "output")
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n"]
    for tile in tiles:
        # An absolute path cannot be mistaken for an option.
        command += ["-ss", f"{tile.sample_s:.3f}", "-i", str(tile.path.absolute())]
    command += ["-filter_complex", sheet_graph(tiles, fonts), "-map", "[sheet]", "-frames:v", "1"]
    command += ["-c:v", "png", "-f", "image2", "-update", "1", str(output.absolute())]
    return command


def png_size(path: Path) -> tuple[int, int]:
    """Width and height from the header of a PNG file; any other file is refused."""
    require_instance(path, Path, "path")
    try:
        with path.open("rb") as handle:
            header = handle.read(_PNG_HEADER_BYTES)
    except OSError as error:
        raise ClipError(f"cannot read {path.name}: {error}") from error
    if len(header) < _PNG_HEADER_BYTES or header[:8] != _PNG_SIGNATURE or header[12:16] != b"IHDR":
        raise ClipError(f"{path.name} is not a PNG picture")
    width, height = struct.unpack(">II", header[16:])
    return width, height


class SheetMaker:
    """Draws one sheet at a time; ffmpeg, ffprobe and the disk check can be swapped for fakes."""

    def __init__(
        self,
        fonts: FontPaths = DEFAULT_FONTS,
        run: BytesRunner = subprocess.run,
        free_space: FreeSpace = free_bytes,
    ) -> None:
        self._fonts = require_instance(fonts, FontPaths, "fonts")
        self._run = run
        self._free_space = free_space

    def check_ready(self, folder: Path) -> None:
        """Fails early on a missing font or a nearly full disk, before anything is written."""
        require_instance(folder, Path, "folder")
        self._fonts.require()
        require_room(folder, self._free_space)

    def make(self, source: Path, target: Path) -> MadeSheet:
        """Draws the sheet of the clips in `source` to `target`, which must not exist."""
        require_instance(source, Path, "source")
        require_instance(target, Path, "target")
        if target.suffix.lower() != SHEET_SUFFIX:
            raise ClipError(
                f"a sheet is a PNG picture, so its name must end in {SHEET_SUFFIX}: {target.name}"
            )
        partial = part_path(target)
        refuse_taken(target)
        refuse_taken(partial)
        clips = list_clips(source)
        self._require_countable(source, clips)
        self.check_ready(target.parent)
        tiles = [tile_for(clip, read_facts(clip, self._run)) for clip in clips]
        grid = Grid(len(tiles))
        LOG.info("drawing %s from %d clips of %s", target.name, len(tiles), source)
        try:
            self._draw(tiles, grid, target, partial)
            place_without_replacing(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return MadeSheet(
            target,
            tuple(tile.path.name for tile in tiles),
            grid.size,
            sha256_of(target),
            target.stat().st_size,
        )

    @staticmethod
    def _require_countable(source: Path, clips: Sequence[Path]) -> None:
        if not clips:
            LOG.warning("no %s clips in %s", CLIP_SUFFIX, source)
            raise ClipError(f"there are no {CLIP_SUFFIX} clips in {source} to show")
        if len(clips) > MAX_TILES:
            LOG.warning("%d clips in %s are too many for one sheet", len(clips), source)
            raise ClipError(f"{source} holds {len(clips)} clips; a sheet shows {MAX_TILES} at most")

    def _draw(self, tiles: Sequence[Tile], grid: Grid, target: Path, partial: Path) -> None:
        argv = sheet_command(tiles, partial, self._fonts)
        timeout = TIMEOUT_BASE_S + TIMEOUT_PER_TILE_S * len(tiles)
        run_media_tool(argv, timeout, self._run, f"draw {target.name}")
        require_written(partial, target.name)
        found = png_size(partial)
        if found != grid.size:
            wanted = "x".join(str(side) for side in grid.size)
            raise ClipError(f"{target.name} came out {found[0]}x{found[1]}, expected {wanted}")
