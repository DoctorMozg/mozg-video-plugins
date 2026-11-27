"""The contact sheets of a take drawn in one ffmpeg pass: grids of frames and the large ones."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.judge_layout import COLUMNS, ROWS, LargeFrame, Layout, Picture
from falkit.ledger_cli_write import Refusal
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

CELL_WIDTH = 384
LAST_WIDTH = 1024
LAST_NAME = "last-frame-large.png"
_PADDING = 3
_HEAD = ("-nostdin", "-v", "error", "-protocol_whitelist", "file")
_ONE_FRAME = ("-frames:v", "1", "-update", "1", "-y")


class ContactError(FalError):
    """ffmpeg drew no contact sheet of the take, or left a picture out."""


@dataclass(frozen=True)
class ContactSheets:
    """Where the pictures lie: one file for each picture of the layout, the large last frame, and
    one for each other frame the layout draws large, in its order."""

    folder: Path
    layout: Layout
    pictures: tuple[Path, ...]
    last_large: Path
    large: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        if len(self.large) != len(self.layout.large):
            raise ValueError(
                f"the layout draws {len(self.layout.large)} large frame(s), and "
                f"{len(self.large)} file(s) are given for them"
            )


def prepare_folder(folder: Path | None) -> Path:
    """A new folder for the pictures: the one asked for, which must not exist, else a temp one."""
    if folder is None:
        return Path(tempfile.mkdtemp(prefix="falkit-judge-"))
    if folder.exists():
        raise Refusal(f"{folder} already exists; the pictures go into a new folder")
    folder.mkdir(parents=True)
    return folder


def _name(picture: Picture) -> str:
    first, last = picture.cells[0], picture.cells[-1]
    if picture.kind == "sheet":
        return f"picture-{picture.number:02d}-sheet-t{first.seconds:.2f}s.png"
    return f"picture-{picture.number:02d}-window-f{first.frame:03d}-f{last.frame:03d}.png"


def _large_name(large: LargeFrame) -> str:
    return f"large-{large.ref}-f{large.frame:03d}.png"


def _one_large(frame: int, label: str, out: str) -> str:
    return f"[{label}]select=eq(n\\,{frame - 1}),scale=min({LAST_WIDTH}\\,iw):-2[{out}]"


def _grid(picture: Picture, label: str) -> str:
    """Selects the picture's frames by their number, so a frame is never picked by its time."""
    chosen = "+".join(f"eq(n\\,{cell.frame - 1})" for cell in picture.cells)
    scale = f"scale=min({CELL_WIDTH}\\,iw):-2"
    tile = f"tile={COLUMNS}x{ROWS}:padding={_PADDING}:color=black"
    return f"[{label}]select={chosen},{scale},{tile}[o{picture.number}]"


def _graph(layout: Layout) -> str:
    count = len(layout.pictures)
    branches = count + 1 + len(layout.large)
    split = f"[0:v]split={branches}" + "".join(f"[b{place}]" for place in range(branches))
    grids = [_grid(each, f"b{place}") for place, each in enumerate(layout.pictures)]
    last = _one_large(layout.last.frame, f"b{count}", "olast")
    larges = [
        _one_large(each.frame, f"b{count + place}", f"ox{place}")
        for place, each in enumerate(layout.large, start=1)
    ]
    return ";".join([split, *grids, last, *larges])


def _command(video: Path, layout: Layout, targets: list[Path], larges: list[Path]) -> list[str]:
    outputs: list[str] = []
    for picture, target in zip(layout.pictures, targets, strict=True):
        outputs += ["-map", f"[o{picture.number}]", *_ONE_FRAME, str(target)]
    labels = ["olast", *(f"ox{place}" for place in range(1, len(layout.large) + 1))]
    for label, target in zip(labels, larges, strict=True):
        outputs += ["-map", f"[{label}]", *_ONE_FRAME, str(target)]
    return [
        FFMPEG,
        *_HEAD,
        *["-i", str(video), "-an", "-sn", "-dn"],
        *["-filter_complex", _graph(layout)],
        *outputs,
    ]


def render_contact(
    video: Path, layout: Layout, folder: Path, runner: ProcessRunner
) -> ContactSheets:
    """Draws every picture of the layout into the existing folder, decoding the take once."""
    if not isinstance(video, Path) or not video.is_file():
        raise ValueError(f"video must be a file, got {quoted(video)}")
    if not isinstance(layout, Layout):
        raise ValueError(f"layout must be a Layout, got {quoted(layout)}")
    if not folder.is_dir():
        raise ValueError(f"folder must be an existing folder, got {quoted(folder)}")
    targets = [folder / _name(each) for each in layout.pictures]
    larges = [folder / LAST_NAME, *(folder / _large_name(each) for each in layout.large)]
    done = runner.run(_command(video, layout, targets, larges), SCAN_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise ContactError(f"ffmpeg drew no contact sheet of {quoted(video.name)}: {reason}")
    for path in [*targets, *larges]:
        if not path.is_file() or path.stat().st_size == 0:
            raise ContactError(f"ffmpeg finished but left no picture at {path.name}")
    LOG.info("%d picture(s) of %s are in %s", len(targets) + len(larges), video.name, folder)
    return ContactSheets(folder, layout, tuple(targets), larges[0], tuple(larges[1:]))


def render_windows(
    video: Path, pictures: Sequence[Picture], folder: Path, runner: ProcessRunner
) -> tuple[Path, ...]:
    """Draws grids of frames the layout does not hold, such as a held prop's, in one decode."""
    if not isinstance(video, Path) or not video.is_file():
        raise ValueError(f"video must be a file, got {quoted(video)}")
    if not pictures:
        raise ValueError("pictures must name at least one picture to draw")
    if not folder.is_dir():
        raise ValueError(f"folder must be an existing folder, got {quoted(folder)}")
    split = f"[0:v]split={len(pictures)}" + "".join(f"[b{place}]" for place in range(len(pictures)))
    grids = [_grid(each, f"b{place}") for place, each in enumerate(pictures)]
    targets = [folder / _name(each) for each in pictures]
    outputs: list[str] = []
    for picture, target in zip(pictures, targets, strict=True):
        outputs += ["-map", f"[o{picture.number}]", *_ONE_FRAME, str(target)]
    command = [
        FFMPEG,
        *_HEAD,
        *["-i", str(video), "-an", "-sn", "-dn"],
        *["-filter_complex", ";".join([split, *grids])],
        *outputs,
    ]
    done = runner.run(command, SCAN_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise ContactError(f"ffmpeg drew no window of {quoted(video.name)}: {reason}")
    for path in targets:
        if not path.is_file() or path.stat().st_size == 0:
            raise ContactError(f"ffmpeg finished but left no picture at {path.name}")
    LOG.info("%d window(s) of %s are in %s", len(targets), video.name, folder)
    return tuple(targets)
