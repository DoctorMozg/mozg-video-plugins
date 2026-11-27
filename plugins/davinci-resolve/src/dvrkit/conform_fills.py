"""Names the shots whose kept picture is shorter than the plan or than the voice over it, and no
fill covers the rest."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence

from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Shot, Stem
from dvrkit.conform_run import RunContext
from dvrkit.conform_values import Segment, StemPlacement

LOG = logging.getLogger(__name__)

# A frame short is rounding, not a gap.
_TOLERANCE_FRAMES = 1
_FIX = (
    "plan a shot with `fills` naming it or `falkit plan fill PLAN --after REQUEST --seconds N`; "
    "a hold, slow-down or push-in is no fill"
)


class FillAudit:
    """Reports, as warnings of the plan, each generated shot of the main line whose kept picture
    and the fills after it run out before the shot plans to, or before its voice line does."""

    def __init__(self, ctx: RunContext, layout: PictureLayout, main_line: Sequence[Shot]) -> None:
        self._ctx = ctx
        self._main_line = tuple(main_line)
        # A black gap stands in for a fill whose take is not made yet, and covers like the take.
        self._placed = {segment.shot_id: segment for segment in layout.segments}

    def check(self, stems: Iterable[Stem], placements: Iterable[StemPlacement]) -> None:
        voices = self._voice_ends(stems, placements)
        for position, shot in enumerate(self._main_line):
            own = self._placed.get(shot.shot_id)
            if shot.origin != "generated" or shot.fills is not None:
                continue
            if own is None or own.kind != "shot":
                continue
            run_end = self._run_end(position, own)
            wanted_end = max(
                own.start_frame + self._ctx.frames(shot.planned_s, f"planned_s of {shot.shot_id}"),
                voices.get(shot.shot_id, 0),
            )
            if wanted_end - run_end > _TOLERANCE_FRAMES:
                self._report(shot, own, run_end, wanted_end, voices.get(shot.shot_id))

    def _run_end(self, position: int, own: Segment) -> int:
        """Where the picture of the shot ends once the fills that follow it are counted."""
        end = own.end_frame
        for later in self._main_line[position + 1 :]:
            placed = self._placed.get(later.shot_id)
            if later.fills != self._main_line[position].shot_id or placed is None:
                break
            end = placed.end_frame
        return end

    def _voice_ends(
        self, stems: Iterable[Stem], placements: Iterable[StemPlacement]
    ) -> dict[str, int]:
        """The frame where the longest voice line of each shot ends, as the placement has it."""
        placed = {each.stem_id: each for each in placements}
        ends: dict[str, int] = {}
        for stem in stems:
            found = placed.get(stem.stem_id)
            if stem.kind != "voice" or stem.shot_id is None or found is None:
                continue
            end = found.start_frame + (found.source_out - found.source_in)
            ends[stem.shot_id] = max(ends.get(stem.shot_id, 0), end)
        return ends

    def _report(
        self, shot: Shot, own: Segment, run_end: int, wanted_end: int, voice_end: int | None
    ) -> None:
        fps = self._ctx.fps
        have_s, missing_s = (run_end - own.start_frame) / fps, (wanted_end - run_end) / fps
        reason = f"the shot plans {shot.planned_s:g} s"
        if voice_end is not None and voice_end >= wanted_end:
            reason = f"the voice line over it runs {(voice_end - own.start_frame) / fps:.2f} s"
        LOG.info("shot %s: %.2f s of picture, %.2f s missing", shot.shot_id, have_s, missing_s)
        self._ctx.warn(
            "fill_needed",
            shot.pointer,
            f"shot {shot.shot_id} has {have_s:.2f} s of picture and {reason}, so {missing_s:.2f} s "
            f"are missing: {_FIX}",
        )
