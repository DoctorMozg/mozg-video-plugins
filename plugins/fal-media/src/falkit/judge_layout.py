"""Which frames of a take go into which picture, and where each lies; no pixels are touched here."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

COLUMNS = 4
ROWS = 3
CELLS = COLUMNS * ROWS
# 4 frames a second is what the judges of earlier productions read a take at.
SHEET_STEP_S = 0.25
# Six pictures of twelve hold 18 s at 4 fps; a longer take is read at a wider step, not refused.
MAX_SHEETS = 6
# A take that cuts more often than this is lost anyway, and a judge is not asked about every cut.
MAX_WINDOWS = 8
LAST_REF = "L"
ONSET_REF = "I"
OUT_REF = "E"
# The frames before and after an impact onset that go large beside it (t0-3, t0, t0+3).
ONSET_SPAN = 3
# Each onset costs the judge three full pictures; a take that breaks more often is lost anyway.
MAX_ONSETS = 3
WINDOW_KINDS: tuple[str, ...] = ("cut", "flash", "black")
_REF = re.compile(r"([1-9][0-9]*)\.([1-9][0-9]*)")
_KEY_CHARS = 12
# A run of frames longer than a window shows from this many frames before it begins.
_LEAD_IN = 3

PictureKind = Literal["sheet", "window"]
LargeKind = Literal["onset", "out_point"]


@dataclass(frozen=True)
class Cell:
    """One frame in its place: `cell` counts 1 to 12, row by row from the top left."""

    picture: int
    cell: int
    frame: int
    seconds: float

    @property
    def row(self) -> int:
        return (self.cell - 1) // COLUMNS + 1

    @property
    def col(self) -> int:
        return (self.cell - 1) % COLUMNS + 1

    @property
    def ref(self) -> str:
        return f"{self.picture}.{self.cell}"

    def legend(self) -> str:
        where = f"Picture {self.picture}, cell {self.cell} (row {self.row}, col {self.col})"
        return f"{where}: frame {self.frame}, {self.seconds:.2f} s"


@dataclass(frozen=True)
class LastFrame:
    """The large last frame, which is cited as `L` and has no place in a grid."""

    frame: int
    seconds: float


@dataclass(frozen=True)
class LargeFrame:
    """A frame drawn large on its own, cited by `ref`: near an impact onset, or a window's end."""

    ref: str
    kind: LargeKind
    frame: int
    seconds: float
    # The frame of the impact onset that an onset's frames stand around; None for an out point.
    onset: int | None = None


@dataclass(frozen=True)
class OutPoint:
    """Where a window of the take ends at a joint: the seconds the plan asks and the frame shown."""

    join: str
    at_s: float
    # An out point at the take's last frame is the large last frame, `L`.
    ref: str
    frame: int


@dataclass(frozen=True)
class Picture:
    """A grid of up to twelve frames; a window is the dense one around a scan event."""

    number: int
    kind: PictureKind
    cells: tuple[Cell, ...]
    event: ScanEvent | None = None


@dataclass(frozen=True)
class Layout:
    """Every picture of a take's sheet, its large last frame and the other frames drawn large."""

    pictures: tuple[Picture, ...]
    last: LastFrame
    step_s: float
    large: tuple[LargeFrame, ...] = ()
    out_points: tuple[OutPoint, ...] = ()

    @property
    def sheets(self) -> tuple[Picture, ...]:
        return tuple(each for each in self.pictures if each.kind == "sheet")

    @property
    def windows(self) -> tuple[Picture, ...]:
        return tuple(each for each in self.pictures if each.kind == "window")

    @property
    def key(self) -> str:
        """Changes with any cell, so an answer that cites cells is tied to the layout it saw."""
        table = [
            [each.number, each.kind, [cell.frame for cell in each.cells]] for each in self.pictures
        ]
        parts: list[object] = [table, self.last.frame]
        # Left out when empty, so a layout drawn before large frames existed keeps its key.
        if self.large:
            parts.append([[each.ref, each.frame] for each in self.large])
        body = json.dumps(parts, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()[:_KEY_CHARS]

    def window_for(self, event: ScanEvent) -> Picture | None:
        """The window drawn for the event, else another that shows its first frames, else none."""
        shown = [each for each in self.windows if each.event == event]
        shown += [
            each
            for each in self.windows
            if _holds(each.cells[0].frame, each.cells[-1].frame, event)
        ]
        return shown[0] if shown else None

    def locate(self, ref: object) -> Cell | LastFrame | LargeFrame | None:
        """The cell a reference such as `2.5` names, the large last frame for `L`, or a large
        frame by its own reference, such as `I1.2` or `E1`."""
        if ref == LAST_REF:
            return self.last
        large = next((each for each in self.large if each.ref == ref), None)
        if large is not None:
            return large
        found = _REF.fullmatch(ref) if isinstance(ref, str) else None
        if found is None:
            return None
        number, place = int(found[1]), int(found[2])
        if not 1 <= number <= len(self.pictures):
            return None
        cells = self.pictures[number - 1].cells
        return cells[place - 1] if 1 <= place <= len(cells) else None

    def nearest(self, frame: int) -> Cell:
        """The cell of a contact sheet whose frame is closest to the frame number given."""
        cells = [cell for each in self.sheets for cell in each.cells]
        return min(cells, key=lambda cell: abs(cell.frame - frame))

    def legend(self) -> tuple[str, ...]:
        return tuple(cell.legend() for each in self.pictures for cell in each.cells)


def _step_for(last_s: float) -> float:
    """4 fps, or wider when the take would need more than the pictures the sheet may hold."""
    most = MAX_SHEETS * CELLS
    if last_s / SHEET_STEP_S + 1 <= most:
        return SHEET_STEP_S
    return last_s / (most - 1)


def _nearest(times: Sequence[float], mark: float) -> int:
    """The index of the frame whose time is closest to `mark`; the earlier one on a tie."""
    index = bisect_left(times, mark)
    if index == 0:
        return 0
    if index == len(times):
        return len(times) - 1
    return index if times[index] - mark < mark - times[index - 1] else index - 1


def _sampled(times: Sequence[float], step: float) -> list[int]:
    """The frame nearest each mark, from 0 s on, once each and in order."""
    marks = [place * step for place in range(int(times[-1] / step + 1e-9) + 1)]
    found: list[int] = []
    for mark in marks:
        index = _nearest(times, mark)
        if not found or found[-1] != index:
            found.append(index)
    return found


def _cells(picture: int, indices: Sequence[int], times: Sequence[float]) -> tuple[Cell, ...]:
    return tuple(
        Cell(picture, place, index + 1, times[index])
        for place, index in enumerate(indices, start=1)
    )


def _holds(first: int, last: int, event: ScanEvent) -> bool:
    """Whether frames `first` to `last` hold the event's first frame and the one after it."""
    return first <= event.from_frame and min(event.to_frame, event.from_frame + 1) <= last


def _window_start(event: ScanEvent, count: int) -> int:
    """The first frame index of the window: centred on the event, or at the start of a long run."""
    first, last = event.from_frame - 1, event.to_frame - 1
    if last - first >= CELLS - 4:
        start = first - _LEAD_IN
    else:
        start = round((first + last) / 2 - (CELLS - 1) / 2)
    return max(0, min(start, count - CELLS))


def _onset_frames(scan: TakeScan) -> list[LargeFrame]:
    """Three frames around each impact onset, cited `I1.1` to `I1.3`; fewer at the take's ends."""
    times, impacts = scan.times, scan.events_of("impact")
    if len(impacts) > MAX_ONSETS:
        LOG.info(
            "%d impact onset(s) beyond the first %d drawn large",
            len(impacts) - MAX_ONSETS,
            MAX_ONSETS,
        )
    found: list[LargeFrame] = []
    for number, impact in enumerate(impacts[:MAX_ONSETS], start=1):
        onset = impact.from_frame
        around = sorted({max(1, onset - ONSET_SPAN), onset, min(len(times), onset + ONSET_SPAN)})
        found += [
            LargeFrame(f"{ONSET_REF}{number}.{place}", "onset", frame, times[frame - 1], onset)
            for place, frame in enumerate(around, start=1)
        ]
    return found


def _out_frames(
    times: Sequence[float], asked: Mapping[str, float]
) -> tuple[list[LargeFrame], list[OutPoint]]:
    """The frame of each window's out point, drawn large once each unless it is the last frame."""
    shown: dict[int, str] = {len(times): LAST_REF}
    large: list[LargeFrame] = []
    points: list[OutPoint] = []
    for join, at_s in sorted(asked.items(), key=lambda item: (item[1], item[0])):
        if at_s > times[-1] + SHEET_STEP_S:
            LOG.warning("the out point of %s at %.2f s lies past the take's end", join, at_s)
        frame = _nearest(times, at_s) + 1
        ref = shown.get(frame)
        if ref is None:
            ref = shown[frame] = f"{OUT_REF}{len(large) + 1}"
            large.append(LargeFrame(ref, "out_point", frame, times[frame - 1]))
        points.append(OutPoint(join, at_s, ref, frame))
    return large, points


def _checked_outs(out_points: object) -> Mapping[str, float]:
    if not isinstance(out_points, Mapping) or not all(
        isinstance(join, str) and join and is_number(at_s) and at_s >= 0
        for join, at_s in out_points.items()
    ):
        raise ValueError(
            f"out_points must map join ids to seconds, 0 or more, got {quoted(out_points)}"
        )
    return out_points


def plan_layout(scan: TakeScan, out_points: Mapping[str, float] | None = None) -> Layout:
    """The pictures of a take's sheet; the same scan and out points always give the same layout.
    `out_points` holds the seconds where the take's windows end, by the joint they end at."""
    if not isinstance(scan, TakeScan):
        raise ValueError(f"scan must be a TakeScan, got {quoted(scan)}")
    asked = _checked_outs({} if out_points is None else out_points)
    times = scan.times
    if not times:
        raise ValueError("scan holds no frame times")
    step = _step_for(times[-1])
    sampled = _sampled(times, step)
    pictures: list[Picture] = []
    for start in range(0, len(sampled), CELLS):
        number = len(pictures) + 1
        pictures.append(
            Picture(number, "sheet", _cells(number, sampled[start : start + CELLS], times))
        )
    skipped = 0
    drawn: list[tuple[int, int]] = []
    for event in scan.events_of(*WINDOW_KINDS):
        if any(_holds(first, last, event) for first, last in drawn):
            continue
        if len(drawn) >= MAX_WINDOWS:
            skipped += 1
            continue
        begin = _window_start(event, len(times))
        indices = range(begin, min(begin + CELLS, len(times)))
        drawn.append((indices[0] + 1, indices[-1] + 1))
        number = len(pictures) + 1
        pictures.append(Picture(number, "window", _cells(number, indices, times), event))
    last = LastFrame(len(times), times[-1])
    outs, points = _out_frames(times, asked)
    large = (*_onset_frames(scan), *outs)
    LOG.info(
        "layout: %d sheet picture(s), %d window(s), %d event(s) without one, %d large frame(s)",
        len(pictures) - len(drawn),
        len(drawn),
        skipped,
        len(large),
    )
    return Layout(tuple(pictures), last, step, large, tuple(points))
