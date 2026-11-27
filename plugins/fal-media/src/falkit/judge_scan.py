"""The free scan of a take: cuts, flashes, black frames, freezes, a bad start and impact onsets."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from operator import sub
from typing import Literal, get_args

from falkit.judge_impact import find_impacts
from falkit.judge_raster import Frame
from falkit.motion_thresholds import MotionThresholds
from falkit.text import quoted

LOG = logging.getLogger(__name__)

EventKind = Literal["cut", "flash", "black", "freeze", "bad_start", "impact"]
EVENT_KINDS: tuple[str, ...] = get_args(EventKind)
# Frame times are rounded to the microsecond, so a hold of exactly the minimum may fall just short.
_TIME_SLACK = 0.001


@dataclass(frozen=True)
class ScanEvent:
    """Frames `from_frame` to `to_frame` (from 1) and their times, and the `score` measured.

    The score is the jump (cut), the lesser edge (flash), the darkest grey (black), the seconds held
    (freeze), the distance from the settled shot (bad start) or the largest cell jump (impact).
    """

    kind: EventKind
    from_frame: int
    to_frame: int
    from_s: float
    to_s: float
    score: float


class _Diffs:
    """The mean absolute grey difference between two frames, measured once for each pair."""

    def __init__(self, frames: Sequence[Frame]) -> None:
        self._frames = frames
        self._seen: dict[tuple[int, int], float] = {}

    def __call__(self, first: int, second: int) -> float:
        key = (first, second) if first <= second else (second, first)
        found = self._seen.get(key)
        if found is None:
            before, after = self._frames[key[0]].pixels, self._frames[key[1]].pixels
            found = sum(map(abs, map(sub, before, after))) / len(before)
            self._seen[key] = found
        return found


class _Scan:
    """One pass of every detector, each leaving its frames out of the next: one event a frame."""

    def __init__(self, frames: Sequence[Frame], limits: MotionThresholds) -> None:
        self._frames = frames
        self._limits = limits
        self._diff = _Diffs(frames)
        self._luma = [frame.luma for frame in frames]
        self._taken: set[int] = set()
        self.events: list[ScanEvent] = []

    def _note(self, kind: EventKind, first: int, last: int, score: float) -> None:
        start, end = self._frames[first], self._frames[last]
        self._taken.update(range(first, last + 1))
        self.events.append(
            ScanEvent(kind, start.number, end.number, start.seconds, end.seconds, score)
        )
        LOG.debug("%s at frames %d to %d, score %.3f", kind, start.number, end.number, score)

    def bad_start(self) -> None:
        """The first frames, unlike the shot that follows, which settles inside the window."""
        limits, frames = self._limits, self._frames
        end = max(
            index
            for index, frame in enumerate(frames)
            if frame.seconds - frames[0].seconds <= limits.start_window_s
        )
        jumps = [
            index
            for index in range(1, end + 1)
            if self._diff(index - 1, index) >= limits.start_jump_diff
        ]
        if not jumps:
            return
        # A cut-sized jump is the shot arriving; flicker after it must not move the settling point.
        arrivals = [index for index in jumps if self._diff(index - 1, index) >= limits.cut_diff]
        settled = (arrivals or jumps)[-1]
        # A jump into black is a dip, not a shot that the start gave way to.
        if self._luma[settled] < limits.black_luma:
            return
        if any(self._diff(index, settled) < limits.start_unlike_diff for index in range(settled)):
            return
        self._note("bad_start", 0, settled - 1, self._diff(0, settled))

    def black(self) -> None:
        run: list[int] = []
        for index in range(len(self._frames)):
            if index not in self._taken and self._luma[index] < self._limits.black_luma:
                run.append(index)
                continue
            self._note_black(run)
            run = []
        self._note_black(run)

    def _note_black(self, run: list[int]) -> None:
        if run:
            self._note("black", run[0], run[-1], min(self._luma[index] for index in run))

    def flash(self) -> None:
        last = len(self._frames) - 1
        index = 1
        while index < last:
            end = self._flash_end(index)
            if end is None:
                index += 1
                continue
            before, after = index - 1, end + 1
            score = min(self._diff(before, index), self._diff(end, after))
            self._note("flash", index, end, score)
            index = after

    def _flash_end(self, first: int) -> int | None:
        """The last frame of a flash that starts at `first`, or None if none starts there."""
        limits = self._limits
        before = first - 1
        if first in self._taken or before in self._taken:
            return None
        if self._diff(before, first) < limits.flash_diff:
            return None
        for last in range(first, min(first + limits.flash_max_frames, len(self._frames) - 1)):
            after = last + 1
            if last in self._taken or after in self._taken:
                return None
            if (
                self._diff(last, after) >= limits.flash_diff
                and self._diff(before, after) <= limits.flash_alike_diff
            ):
                return last
        return None

    def cuts(self) -> None:
        """A jump between two frames that no earlier detector claimed, flash and black skipped."""
        free = [index for index in range(len(self._frames)) if index not in self._taken]
        for before, after in pairwise(free):
            jump = self._diff(before, after)
            if jump < self._limits.cut_diff:
                continue
            start, end = self._frames[before], self._frames[after]
            self.events.append(
                ScanEvent("cut", start.number, end.number, start.seconds, end.seconds, jump)
            )
            LOG.debug("cut between frames %d and %d, jump %.2f", start.number, end.number, jump)

    def freezes(self) -> None:
        """Frames that repeat one picture for at least the minimum, apart from the claimed ones."""
        limits, frames = self._limits, self._frames
        first = 0
        for index in range(1, len(frames) + 1):
            repeats = (
                index < len(frames)
                and index not in self._taken
                and index - 1 not in self._taken
                and self._diff(index - 1, index) <= limits.freeze_diff
            )
            if repeats:
                continue
            last = index - 1
            held = frames[last].seconds - frames[first].seconds
            if last > first and held >= limits.freeze_min_s - _TIME_SLACK:
                self._note("freeze", first, last, held)
            first = index

    def impacts(self, fine: Sequence[Frame]) -> None:
        """Onsets of a local break in the finer frames, where no other event took the frame."""
        # A cut takes no frame of its own, so the frame after it is left out here by hand.
        claimed = self._taken | {event.to_frame - 1 for event in self.events if event.kind == "cut"}
        for impact in find_impacts(fine, self._limits.impact, claimed):
            index = impact.number - 1
            self._note("impact", index, index, impact.jump)


def _checked(frames: Sequence[Frame]) -> None:
    if not frames or not all(isinstance(frame, Frame) for frame in frames):
        raise ValueError(f"frames must be a non-empty list of Frame, got {quoted(frames)}")
    size = len(frames[0].pixels)
    if size == 0 or any(len(frame.pixels) != size for frame in frames):
        raise ValueError("every frame must hold the same non-zero number of pixels")
    if any(after.seconds < before.seconds for before, after in pairwise(frames)):
        raise ValueError("the frames must be in the order of their times")


def _paired(frames: Sequence[Frame], fine: Sequence[Frame]) -> None:
    _checked(fine)
    if len(fine) != len(frames):
        raise ValueError(f"the finer decode holds {len(fine)} frames, the scan's {len(frames)}")
    if any(each.seconds != other.seconds for each, other in zip(frames, fine, strict=True)):
        raise ValueError("the finer decode must hold the frames of the scan at the same times")


def scan_frames(
    frames: Sequence[Frame], limits: MotionThresholds, fine: Sequence[Frame] | None = None
) -> tuple[ScanEvent, ...]:
    """Every event in the frames of one take, in the order it happens; none for a calm take.
    Impact onsets are looked for only in `fine`, the same frames decoded at the impact size."""
    _checked(frames)
    if not isinstance(limits, MotionThresholds):
        raise ValueError(f"limits must be MotionThresholds, got {quoted(limits)}")
    if fine is not None:
        _paired(frames, fine)
    scan = _Scan(frames, limits)
    if len(frames) >= 3:
        scan.bad_start()
    scan.black()
    if len(frames) >= 3:
        scan.flash()
    scan.cuts()
    scan.freezes()
    if fine is not None:
        scan.impacts(fine)
    order = {kind: place for place, kind in enumerate(EVENT_KINDS)}
    found = tuple(sorted(scan.events, key=lambda event: (event.from_frame, order[event.kind])))
    LOG.info("scan of %d frames found %d event(s)", len(frames), len(found))
    return found
