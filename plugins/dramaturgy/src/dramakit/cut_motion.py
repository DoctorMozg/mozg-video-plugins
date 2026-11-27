"""How much each shot of a bound cut moves inside its window: small grey frames six times a
second and the mean absolute difference between neighbours, held against a near-static value."""

from __future__ import annotations

import logging
import operator
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Final, Protocol

from dramakit.cut_frames import run_tool
from dramakit.cut_manifest import BoundCut, Window
from dramakit.errors import DataFileError
from dramakit.evidence import Evidence
from dramakit.jsondata import (
    as_number,
    as_object,
    as_text,
    broken,
    guarded,
    read_evidence_list,
)
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "cut.json"
GREY_WIDTH: Final = 64
GREY_HEIGHT: Final = 36
FRAMES_PER_S: Final = 6
_FRAME_BYTES: Final = GREY_WIDTH * GREY_HEIGHT


class GreyReader(Protocol):
    def __call__(self, source: Path, window: Window) -> list[bytes]:
        """The window of `source` as 64 x 36 grey frames, six a second, one byte a pixel."""


@dataclass(frozen=True)
class MotionData:
    """The near-static value and what it rests on, from data/cut.json."""

    near_static: float
    unit: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Motion:
    shot_id: str
    # None when the window gives fewer than two frames to compare.
    value: float | None
    near_static: bool


def load_motion_data(path: Path | None = None) -> MotionData:
    """Loads the shipped motion row, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the cut file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    return parse_motion_data(data, str(target))


def parse_motion_data(data: object, source: str) -> MotionData:
    """The motion row of decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", ("motion",))
        row = as_object(top["motion"], "motion", ("near_static", "unit", "evidence"))
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    value = guarded(problems, lambda: as_number(row["near_static"], "motion.near_static"), 0.0)
    unit = guarded(problems, lambda: as_text(row["unit"], "motion.unit"), "")
    none: tuple[Evidence, ...] = ()
    evidence = guarded(
        problems, lambda: read_evidence_list(row["evidence"], "motion.evidence"), none
    )
    if value <= 0:
        problems.append(f"motion.near_static must be above 0, got {value:g}")
    if not evidence:
        problems.append("motion.evidence names no source")
    if problems:
        raise broken(source, problems)
    return MotionData(value, unit, evidence)


def ffmpeg_grey(source: Path, window: Window) -> list[bytes]:
    """The window decoded to raw grey frames; a frame cut short at the end is dropped."""
    picture = f"fps={FRAMES_PER_S},scale={GREY_WIDTH}:{GREY_HEIGHT},format=gray"
    command = ["-nostdin", "-v", "error", "-ss", f"{window.in_s:.3f}"]
    command += ["-t", f"{window.length_s:.3f}", "-i", str(source), "-vf", picture]
    raw = run_tool("ffmpeg", [*command, "-f", "rawvideo", "-"], f"measure the motion of {source}")
    whole = len(raw) // _FRAME_BYTES
    return [raw[index * _FRAME_BYTES : (index + 1) * _FRAME_BYTES] for index in range(whole)]


def mean_difference(frames: Sequence[bytes]) -> float | None:
    """The mean absolute difference per pixel between neighbouring frames; None under two."""
    if len(frames) < 2:
        return None
    total = sum(
        sum(map(abs, map(operator.sub, before, after))) for before, after in pairwise(frames)
    )
    return total / ((len(frames) - 1) * len(frames[0]))


def measure_cut(
    cut: BoundCut, data: MotionData, read: GreyReader = ffmpeg_grey
) -> tuple[Motion, ...]:
    """The motion of every shot with a take on the timeline, inserts included, in order."""
    found = []
    for shot in cut.shots:
        if not shot.placed or shot.file is None or shot.skipped:
            continue
        value = mean_difference(read(shot.file, shot.window))
        found.append(Motion(shot.shot_id, value, value is not None and value < data.near_static))
        LOG.debug("%s: motion %s", shot.shot_id, "unmeasured" if value is None else f"{value:.2f}")
    near = sum(each.near_static for each in found)
    LOG.info("%s: %d of %d shot(s) near-static", cut.manifest_id, near, len(found))
    return tuple(found)
