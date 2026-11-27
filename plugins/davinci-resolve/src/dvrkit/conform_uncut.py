"""Names each stretch of picture on the bound timeline that plays past the limit with no cut."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from itertools import pairwise

from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Shot
from dvrkit.conform_run import RunContext
from dvrkit.conform_values import InsertPlacement, Segment
from dvrkit.pacing import UncutLimit

LOG = logging.getLogger(__name__)

_FIX = "cut in an insert over it with `falkit plan cutins PLAN`, or split the shot into two sizes"


class UncutAudit:
    """Warns, in the plan, about each stretch of the main line and its inserts that plays longer
    than the limit. A change of shot is a cut unless the later shot continues the earlier one or an
    insert lies over it; the start and the end of an insert are cuts, and a gap shows no picture."""

    def __init__(
        self, ctx: RunContext, limit: UncutLimit, layout: PictureLayout, shots: Iterable[Shot]
    ) -> None:
        self._ctx = ctx
        self._limit = limit
        self._layout = layout
        self._shots = {shot.shot_id: shot for shot in shots}

    def check(self) -> None:
        allowed = self._ctx.frames(self._limit.max_s, "the uncut limit")
        for start, end in pairwise(sorted(self._cuts())):
            opening = self._opening(start, end)
            if opening is not None and end - start > allowed:
                self._report(opening, start, end)

    def _cuts(self) -> set[int]:
        inserts = self._layout.inserts
        joints = {
            segment.start_frame
            for before, segment in self._with_before()
            if not self._continues(before, segment)
        }
        hidden = {
            joint
            for joint in joints
            if any(each.start_frame < joint < each.end_frame for each in inserts)
        }
        edges = {frame for each in inserts for frame in (each.start_frame, each.end_frame)}
        return {self._layout.length, *(joints - hidden), *edges}

    def _with_before(self) -> list[tuple[Segment | None, Segment]]:
        segments = self._layout.segments
        return list(zip((None, *segments), segments, strict=False))

    def _continues(self, before: Segment | None, segment: Segment) -> bool:
        shot = self._shots.get(segment.shot_id)
        return (
            before is not None
            and before.kind == segment.kind == "shot"
            and shot is not None
            and shot.transition_in == "continuous"
        )

    def _opening(self, start: int, end: int) -> Shot | None:
        """The shot that plays at the start of the span: the topmost insert over it, else the main
        line shot; None where the main line shows a gap."""
        over = [
            each
            for each in self._layout.inserts
            if each.start_frame <= start and end <= each.end_frame
        ]
        if over:
            return self._shots[max(over, key=_stacking).shot_id]
        for segment in self._layout.segments:
            if segment.start_frame <= start < segment.end_frame:
                return self._shots[segment.shot_id] if segment.kind == "shot" else None
        return None

    def _report(self, opening: Shot, start: int, end: int) -> None:
        fps = self._ctx.fps
        start_s, end_s = start / fps, end / fps
        untested = ", UNTESTED" if self._limit.untested else ""
        LOG.info("shot %s: %.2f s to %.2f s plays with no cut", opening.shot_id, start_s, end_s)
        self._ctx.warn(
            "uncut_stretch",
            opening.pointer,
            f"from {start_s:.2f} s to {end_s:.2f} s the picture plays {end_s - start_s:.2f} s with "
            f"no cut, over the {self._limit.max_s:g} s limit ({self._limit.source}{untested}); it "
            f"opens on shot {opening.shot_id}: {_FIX}",
        )


def _stacking(insert: InsertPlacement) -> int:
    return insert.track
