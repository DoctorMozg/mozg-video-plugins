"""Contact sheets of a bound cut: three frames of each shot's window, laid out in cells that a judge
opens with Read, and a cell map that says which shot and second each cell shows."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from dramakit import mediarun
from dramakit.atomic_write import write_text_atomically
from dramakit.cut_manifest import BoundCut
from dramakit.errors import DramaError
from dramakit.panel_grid import PixelSize
from dramakit.review_files import make_folder
from dramakit.text import counted

LOG = logging.getLogger(__name__)

TOOL_TIMEOUT_S: Final = 60.0
# Where in a window the three frames sit: early, middle and late, clear of the cuts.
PARTS: Final = (("1/6", 1 / 6), ("1/2", 1 / 2), ("5/6", 5 / 6))
COLUMNS: Final = 4
ROWS: Final = 4
# A shot's frames stay on one sheet, so a 4 x 4 sheet holds five shots and one empty cell.
SHOTS_PER_SHEET: Final = COLUMNS * ROWS // len(PARTS)
CELL_LONG_SIDE: Final = 384
MAP_FILE: Final = "sheets.txt"
_SHEET_GLOB: Final = "sheet-*.png"
_SHOWN: Final = 160


class CutFramesError(DramaError):
    """A frame or a sheet of the cut cannot be made; the message names the shot and the file."""


class FrameGrabber(Protocol):
    def __call__(self, source: Path, at_s: float, cell: PixelSize, target: Path) -> None:
        """Writes the frame at `at_s` of `source`, fitted into `cell`, as a PNG at `target`."""


class SheetTiler(Protocol):
    def __call__(self, cells: Sequence[Path], columns: int, target: Path) -> None:
        """Lays the cell pictures out left to right, top to bottom, in one PNG at `target`."""


@dataclass(frozen=True)
class FrameTools:
    """What the sheets need from outside, so a test can stand in for ffmpeg."""

    grab: FrameGrabber
    tile: SheetTiler


@dataclass(frozen=True)
class Cell:
    shot_id: str
    part: str
    take_s: float
    cut_s: float


@dataclass(frozen=True)
class Framed:
    """A shot with a take on the timeline and the cells of its frames."""

    shot_id: str
    file: Path
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class Sheet:
    path: Path
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class Sheets:
    sheets: tuple[Sheet, ...]
    map_path: Path

    @property
    def cells(self) -> int:
        return sum(len(each.cells) for each in self.sheets)


def run_tool(program: str, arguments: Sequence[str], doing: str) -> bytes:
    """What the program printed; a missing, slow or failing program is refused with `doing`."""
    try:
        return mediarun.run_tool([program, *arguments], TOOL_TIMEOUT_S).stdout
    except mediarun.ToolError as error:
        LOG.warning("cannot %s: %s", doing, error)
        raise CutFramesError(f"cannot {doing}: {error}") from error


def ffmpeg_grab(source: Path, at_s: float, cell: PixelSize, target: Path) -> None:
    """One frame, scaled into the cell and padded with black, without the source's metadata."""
    doing = f"take the frame at {at_s:.3f} s of {source}"
    fit = f"scale={cell.width}:{cell.height}:force_original_aspect_ratio=decrease"
    pad = f"pad={cell.width}:{cell.height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    # -update 1 stops a name with a percent sign from being read as a frame-number pattern.
    command = ["-nostdin", "-v", "error", "-y", "-ss", f"{at_s:.3f}", "-i", str(source)]
    command += ["-frames:v", "1", "-vf", f"{fit},{pad}", "-update", "1", "-map_metadata", "-1"]
    run_tool("ffmpeg", [*command, str(target)], doing)
    # Past the end of a file ffmpeg encodes nothing and still exits 0.
    if not target.is_file():
        raise CutFramesError(
            f"cannot {doing}: the file has no frame there, so the take ends before its bound "
            "window; check the bind with dvr-manifest check --files"
        )


def ffmpeg_tile(cells: Sequence[Path], columns: int, target: Path) -> None:
    """The cells in rows of `columns`, 4 px of grey between them; a short last row stays dark."""
    if not cells:
        raise ValueError("a sheet needs at least one cell")
    rows = -(-len(cells) // columns)
    inputs = [part for each in cells for part in ("-i", str(each))]
    tile = f"concat=n={len(cells)}:v=1:a=0,tile={columns}x{rows}:padding=4:margin=4:color=0x404040"
    command = ["-nostdin", "-v", "error", "-y", *inputs, "-filter_complex", tile]
    command += ["-frames:v", "1", "-update", "1", str(target)]
    run_tool("ffmpeg", command, f"lay out {target.name}")
    if not target.is_file():
        raise CutFramesError(f"cannot lay out {target.name}: ffmpeg wrote no file")


FFMPEG_FRAME_TOOLS: Final = FrameTools(grab=ffmpeg_grab, tile=ffmpeg_tile)


def cell_size(width: int, height: int) -> PixelSize:
    """The cell of a frame of the timeline: 384 px on its long side, the short side even."""
    long, short = max(width, height), min(width, height)
    other = max(2, round(CELL_LONG_SIDE * short / long / 2) * 2)
    return PixelSize(CELL_LONG_SIDE, other) if width >= height else PixelSize(other, CELL_LONG_SIDE)


def cells_of(cut: BoundCut) -> list[Framed]:
    """The three cells of each shot with a take on the timeline, inserts included, in order."""
    starts = cut.starts()
    found = []
    for shot in cut.shots:
        if not shot.placed or shot.file is None or shot.shot_id not in starts:
            continue
        window, start = shot.window, starts[shot.shot_id]
        cells = tuple(
            Cell(
                shot.shot_id,
                label,
                window.in_s + share * window.length_s,
                start + share * shot.bound_s,
            )
            for label, share in PARTS
        )
        found.append(Framed(shot.shot_id, shot.file, cells))
    return found


def write_sheets(cut: BoundCut, folder: Path, tools: FrameTools = FFMPEG_FRAME_TOOLS) -> Sheets:
    """Writes `sheet-01.png` and on, five shots a sheet, and the cell map, into `folder`.
    Every take is looked for first, so a missing one is named before any frame is taken."""
    shots = cells_of(cut)
    _require_files(shots)
    cell = cell_size(cut.width, cut.height)
    sheets: list[Sheet] = []
    make_folder(folder)
    with tempfile.TemporaryDirectory(prefix=".frames-", dir=folder) as work:
        for first in range(0, len(shots), SHOTS_PER_SHEET):
            group = shots[first : first + SHOTS_PER_SHEET]
            path = folder / f"sheet-{len(sheets) + 1:02d}.png"
            sheets.append(_sheet(group, cell, path, Path(work), tools))
    written = {each.path.name for each in sheets}
    for stale in folder.glob(_SHEET_GLOB):
        if stale.name not in written:
            stale.unlink()
    map_path = folder / MAP_FILE
    write_text_atomically(map_path, map_text(sheets, cell))
    LOG.info("wrote %s of %s to %s", counted(len(sheets), "sheet"), cut.manifest_id, folder)
    return Sheets(tuple(sheets), map_path)


def _sheet(
    group: Sequence[Framed], cell: PixelSize, path: Path, work: Path, tools: FrameTools
) -> Sheet:
    pictures: list[Path] = []
    for shot in group:
        for each in shot.cells:
            picture = work / f"{len(pictures) + 1:02d}-{shot.shot_id}.png"
            tools.grab(shot.file, each.take_s, cell, picture)
            pictures.append(picture)
    partial = work / path.name
    tools.tile(pictures, COLUMNS, partial)
    os.replace(partial, path)
    LOG.debug("%s: %s", path.name, ", ".join(shot.shot_id for shot in group))
    return Sheet(path, tuple(each for shot in group for each in shot.cells))


def _require_files(shots: Sequence[Framed]) -> None:
    missing = [shot for shot in shots if not shot.file.is_file()]
    if missing:
        named = "; ".join(f"{shot.shot_id}: {shot.file}" for shot in missing)
        raise CutFramesError(
            f"{counted(len(missing), 'take')} of the bound cut cannot be found ({named}): bind "
            "the cut again, or move the files back"
        )


def map_text(sheets: Sequence[Sheet], cell: PixelSize) -> str:
    """Which shot and seconds each cell shows, sheet by sheet."""
    lines = [
        f"Contact sheets of the bound cut: cells of {cell}, {COLUMNS} to a row, read left to "
        "right and top to bottom; each shot gives three frames of its window, at 1/6, 1/2 and "
        "5/6 of it. take: the second of the take file; cut: the second of the cut.",
    ]
    for sheet in sheets:
        lines.append("")
        lines.append(sheet.path.name)
        for number, each in enumerate(sheet.cells, 1):
            row, column = divmod(number - 1, COLUMNS)
            lines.append(
                f"  row {row + 1} cell {column + 1}  {each.shot_id}  {each.part}  "
                f"take {each.take_s:.2f} s  cut {each.cut_s:.2f} s"
            )
    return "\n".join(lines) + "\n"
