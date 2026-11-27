"""The onset of a local break: a few cells of a finer picture jump while the rest stays as it is."""

from __future__ import annotations

import logging
from bisect import bisect_left
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import pairwise
from operator import sub

from falkit.judge_raster import Frame
from falkit.motion_thresholds import ImpactThresholds
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

# Frame times are rounded to the microsecond, so a span of exactly a limit may fall just short.
_TIME_SLACK = 0.001


@dataclass(frozen=True)
class Impact:
    """An onset frame (`number` from 1, `seconds` from the first) and the `cells` that jumped into
    it; `jump` is the largest change of one of them, in grey levels."""

    number: int
    seconds: float
    cells: int
    jump: float


class _Grid:
    """The picture cut into cells; measures how much each cell changes between two frames."""

    def __init__(self, limits: ImpactThresholds) -> None:
        width, height, columns, rows = (
            limits.raster_width,
            limits.raster_height,
            limits.columns,
            limits.rows,
        )
        self._width = width
        self._columns = columns
        self._spans = [(c * width // columns, (c + 1) * width // columns) for c in range(columns)]
        self._row_of = [0] * height
        heights = []
        for row in range(rows):
            top, bottom = row * height // rows, (row + 1) * height // rows
            self._row_of[top:bottom] = [row] * (bottom - top)
            heights.append(bottom - top)
        self._sizes = [high * (right - left) for high in heights for left, right in self._spans]
        # Each cell with the cells around it: a thing moving across carries its change among them.
        self._hoods = [
            [
                near_row * columns + near_column
                for near_row in range(max(row - 1, 0), min(row + 2, rows))
                for near_column in range(max(column - 1, 0), min(column + 2, columns))
            ]
            for row in range(rows)
            for column in range(columns)
        ]

    @property
    def cells(self) -> int:
        return len(self._sizes)

    def changes(self, before: bytes, after: bytes) -> list[float]:
        """The mean absolute grey difference of each cell, row by row of cells."""
        sums = [0] * len(self._sizes)
        width = self._width
        for y, row in enumerate(self._row_of):
            start = y * width
            line = list(
                map(abs, map(sub, before[start : start + width], after[start : start + width]))
            )
            base = row * self._columns
            for column, (left, right) in enumerate(self._spans):
                sums[base + column] += sum(line[left:right])
        return [total / size for total, size in zip(sums, self._sizes, strict=True)]

    def around(self, changes: list[float]) -> list[float]:
        """For each cell, the changes of the cell and of the cells around it, added up."""
        return [sum(changes[near] for near in hood) for hood in self._hoods]


class _Pass:
    """The changes of every cell between every two frames, measured once, and the onset test."""

    def __init__(self, frames: Sequence[Frame], limits: ImpactThresholds) -> None:
        grid = _Grid(limits)
        self._limits = limits
        self._times = [frame.seconds for frame in frames]
        # Entry n is how much each cell changed from frame n to frame n + 1.
        self._changes = [grid.changes(a.pixels, b.pixels) for a, b in pairwise(frames)]
        self._around = [grid.around(each) for each in self._changes]
        self._most = limits.max_share * grid.cells

    def jumps(self, index: int) -> list[float]:
        """The changes of the cells that jump into frame `index`; none when it is not local."""
        limits, times = self._limits, self._times
        moment = times[index]
        if moment - times[0] <= limits.baseline_s + _TIME_SLACK:
            return []
        first = bisect_left(times, moment - limits.baseline_s - _TIME_SLACK, 1, index)
        window = self._around[first - 1 : index - 1]
        if not window:
            return []
        into, around = self._changes[index - 1], self._around[index - 1]
        jumped = [
            change
            for cell, change in enumerate(into)
            if change >= limits.jump_diff
            and around[cell] >= limits.jump_ratio * max(earlier[cell] for earlier in window)
        ]
        return jumped if len(jumped) <= self._most else []


def _checked(frames: Sequence[Frame], limits: ImpactThresholds, skip: Collection[int]) -> None:
    if not isinstance(limits, ImpactThresholds):
        raise ValueError(f"limits must be ImpactThresholds, got {quoted(limits)}")
    if (
        not 1 <= limits.columns <= limits.raster_width
        or not 1 <= limits.rows <= limits.raster_height
    ):
        raise ValueError(
            f"a grid of {limits.columns}x{limits.rows} cells must fit the "
            f"{limits.raster_width}x{limits.raster_height} raster, a pixel at least for each cell"
        )
    if not frames or not all(isinstance(frame, Frame) for frame in frames):
        raise ValueError(f"frames must be a non-empty list of Frame, got {quoted(frames)}")
    if any(len(frame.pixels) != limits.raster_width * limits.raster_height for frame in frames):
        raise ValueError(
            f"every frame must hold the {limits.raster_width}x{limits.raster_height} pixels "
            "of the impact raster"
        )
    if any(after.seconds < before.seconds for before, after in pairwise(frames)):
        raise ValueError("the frames must be in the order of their times")
    if isinstance(skip, str) or not all(is_whole(index) for index in skip):
        raise ValueError(f"skip must hold frame indices, got {quoted(skip)}")


def find_impacts(
    frames: Sequence[Frame], limits: ImpactThresholds, skip: Collection[int] = frozenset()
) -> tuple[Impact, ...]:
    """Every onset of a local break in order; `skip` holds frame indices (from 0) taken elsewhere.
    No onset follows another within `gap_s`: what comes after is the same break going on."""
    _checked(frames, limits, skip)
    measured = _Pass(frames, limits)
    found: list[Impact] = []
    for index in range(1, len(frames)):
        frame = frames[index]
        if index in skip or index - 1 in skip:
            continue
        if found and frame.seconds - found[-1].seconds < limits.gap_s - _TIME_SLACK:
            continue
        jumped = measured.jumps(index)
        if not jumped:
            continue
        found.append(Impact(frame.number, frame.seconds, len(jumped), round(max(jumped), 3)))
        LOG.debug(
            "impact onset at frame %d: %d cell(s), the largest jump %.1f",
            frame.number,
            len(jumped),
            max(jumped),
        )
    LOG.info("the impact pass over %d frames found %d onset(s)", len(frames), len(found))
    return tuple(found)
