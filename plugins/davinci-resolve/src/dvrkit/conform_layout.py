"""Lays the shots out back to back, and decides what a shot without a picture becomes."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cached_property

from dvrkit.conform_files import Unusable
from dvrkit.conform_manifest import Shot
from dvrkit.conform_pictures import PictureChooser, PlacedPicture
from dvrkit.conform_run import RunContext
from dvrkit.conform_values import (
    Fallback,
    InsertPlacement,
    Marker,
    MediaFile,
    Segment,
    Skipped,
)
from dvrkit.planned_layout import own_sound
from dvrkit.timecode import seconds_to_frames

LOG = logging.getLogger(__name__)

# The manifest gives a dissolve no length; half a second, shortened to the frames the takes hold.
DISSOLVE_S = 0.5
# A length this close to the one the running sum of planned lengths gives is rounding, not a gap.
SNAP_FRAMES = 1


@dataclass(frozen=True)
class PictureLayout:
    """The pictures of the timeline: its segments, the inserts over them, the shots left out
    (inserts included) and the files they use."""

    segments: tuple[Segment, ...]
    skipped: tuple[Skipped, ...]
    media: dict[str, MediaFile]
    inserts: tuple[InsertPlacement, ...] = ()

    @cached_property
    def _by_shot(self) -> dict[str, Segment]:
        return {segment.shot_id: segment for segment in self.segments}

    @cached_property
    def _starts(self) -> dict[str, int]:
        """Where each placed shot starts, an insert as well; offsets of stems and cues count
        from the start of the shot they name."""
        return {
            **{insert.shot_id: insert.start_frame for insert in self.inserts},
            **{segment.shot_id: segment.start_frame for segment in self.segments},
        }

    @cached_property
    def _skipped_ids(self) -> frozenset[str]:
        return frozenset(entry.shot_id for entry in self.skipped)

    @property
    def length(self) -> int:
        """Frames up to the end of the last picture."""
        return self.segments[-1].end_frame if self.segments else 0

    def segment_of(self, shot_id: str) -> Segment | None:
        return self._by_shot.get(shot_id)

    def start_of(self, shot_id: str) -> int | None:
        return self._starts.get(shot_id)

    def was_skipped(self, shot_id: str) -> bool:
        return shot_id in self._skipped_ids


class _Slot:
    """The stretch of the timeline the latest shot that is no fill was given, which the fills
    after it share."""

    def __init__(self) -> None:
        self.parent: str | None = None
        self.end = 0

    def open(self, shot_id: str, end: int) -> None:
        self.parent, self.end = shot_id, end


class PictureLayouter:
    """Takes the shots that are not inserts in play order; each gets a place, a gap or a skip."""

    def __init__(self, ctx: RunContext, chooser: PictureChooser) -> None:
        self._ctx = ctx
        self._chooser = chooser

    def lay_out(self, shots: Iterable[Shot]) -> PictureLayout:
        segments: list[Segment] = []
        skipped: list[Skipped] = []
        media: dict[str, MediaFile] = {}
        main_line = list(shots)
        planned: list[float] = []
        slot = _Slot()
        for position, shot in enumerate(main_line):
            if shot.is_insert:
                raise ValueError(f"shot {shot.shot_id!r} is an insert, and lies over the shots")
            start = segments[-1].end_frame if segments else 0
            target = self._target(shot, planned, slot, start, main_line, position)
            outcome = self._chooser.choose(shot)
            if isinstance(outcome, PlacedPicture):
                key = f"shot:{shot.shot_id}"
                media[key] = outcome.candidate.media_file(key)
                fitted = self._snapped(outcome, target, media[key])
                entry: Segment | Skipped = self._place(shot, fitted, start, media[key])
            else:
                entry = self._fill(shot, outcome, start, target)
            if isinstance(entry, Skipped):
                skipped.append(entry)
                continue
            if shot.fills is None:
                planned.append(shot.planned_s)
                slot.open(shot.shot_id, start + (target or 0))
            if segments and shot.transition_in == "dissolve":
                entry = self._dissolved(shot, segments[-1], entry, media)
            segments.append(entry)
        return PictureLayout(tuple(segments), tuple(skipped), media)

    def _target(
        self,
        shot: Shot,
        planned: list[float],
        slot: _Slot,
        start: int,
        main_line: list[Shot],
        position: int,
    ) -> int | None:
        """The frames the shot should run so that its cut lies on the running sum of the planned
        lengths: a shot takes the difference of two rounded sums, never a rounding of its own.
        A fill shares the slot of the shot it covers, so the last of them takes what is left."""
        # The shot's own length is checked by name before it is added to a sum.
        self._ctx.frames(shot.planned_s, f"planned_s of shot {shot.shot_id!r}")
        if shot.fills is None:
            fps = self._ctx.fps
            ahead = seconds_to_frames(math.fsum([*planned, shot.planned_s]), fps)
            return max(1, ahead - seconds_to_frames(math.fsum(planned), fps))
        later = main_line[position + 1] if position + 1 < len(main_line) else None
        if slot.parent != shot.fills or (later is not None and later.fills == shot.fills):
            return None
        return slot.end - start if slot.end > start else None

    def _snapped(
        self, picture: PlacedPicture, target: int | None, file: MediaFile
    ) -> PlacedPicture:
        """The picture cut to the target when it is a rounding off, if its file holds the frames."""
        if target is None or not 0 < abs(picture.frames - target) <= SNAP_FRAMES:
            return picture
        end = picture.source_in + target
        if end > (file.frames or 0):
            return picture
        return replace(picture, source_out=end)

    def _place(self, shot: Shot, picture: PlacedPicture, start: int, file: MediaFile) -> Segment:
        muted, unstated = self._own_sound(shot, file)
        segment = Segment(
            kind="shot",
            shot_id=shot.shot_id,
            scene_id=shot.scene_id,
            media_key=f"shot:{shot.shot_id}",
            start_frame=start,
            frames=picture.frames,
            source_in=picture.source_in,
            source_out=picture.source_out,
            muted=muted,
            audio_unstated=unstated,
            key=shot.key,
        )
        self._ctx.check_position(segment.end_frame, f"the end of shot {shot.shot_id!r}")
        if self._ctx.settings.shot_markers:
            note = f"scene {shot.scene_id}, planned {shot.planned_s:g} s"
            self._ctx.mark(Marker(start, "Blue", shot.shot_id, note, segment.frames))
        LOG.debug("shot %s: %d frames at %d", shot.shot_id, segment.frames, start)
        return segment

    def _own_sound(self, shot: Shot, file: MediaFile) -> tuple[bool, bool]:
        """Whether a take's own sound goes on A1 switched off, and whether it is kept only because
        the shot does not say what it carries: it may carry speech."""
        if not file.has_audio:
            return False, False
        found = own_sound(shot, self._ctx.settings.project.take_sound)
        return found.muted, found.unstated

    def _fill(self, shot: Shot, why: Unusable, start: int, target: int | None) -> Segment | Skipped:
        """What stands in for a shot without a picture: a gap, or nothing when it is skipped."""
        ctx = self._ctx
        if shot.fills is not None and shot.criticality != "must":
            return self._pending_fill(shot, why, start, target)
        if shot.criticality == "must":
            ctx.fail(
                "must_unavailable",
                shot.pointer,
                f"shot {shot.shot_id} must be in the film and has no picture: "
                f"{why.reason}, {why.detail}",
            )
        elif shot.fallback == "skip":
            ctx.warn(
                why.reason,
                shot.pointer,
                f"shot {shot.shot_id} has no picture ({why.detail}); it is skipped and the "
                "shots after it move up",
            )
            LOG.debug("shot %s: skipped (%s)", shot.shot_id, why.reason)
            return Skipped(shot.shot_id, shot.scene_id, why.reason)
        else:
            ctx.warn(
                why.reason,
                shot.pointer,
                f"shot {shot.shot_id} has no picture ({why.detail}); black is planned in its place",
            )
        return self._gap(shot, why, start, target=target)

    def _pending_fill(self, shot: Shot, why: Unusable, start: int, target: int | None) -> Segment:
        """Black of the fill's planned length, never a skip: the shots after it must keep the
        places the full picture gives them, which is the point of planning a fill."""
        seconds = self._ctx.frames(shot.planned_s, f"planned_s of shot {shot.shot_id!r}")
        self._ctx.warn(
            "fill_pending",
            shot.pointer,
            f"shot {shot.shot_id} fills the gap after {shot.fills} and has no picture "
            f"({why.detail}); {seconds / self._ctx.fps:.2f} s of black stand in until its take is "
            "bound, so the shots after it keep their places",
        )
        return self._gap(shot, why, start, "black", target)

    def _gap(
        self,
        shot: Shot,
        why: Unusable,
        start: int,
        wanted: Fallback | None = None,
        target: int | None = None,
    ) -> Segment:
        ctx = self._ctx
        wished: Fallback = wanted or ("black" if shot.fallback == "skip" else shot.fallback)
        if wished != "black":
            ctx.warn(
                "fallback_unavailable",
                shot.pointer,
                f"shot {shot.shot_id} wants a {wished} in its place, and no clip made by "
                "dvr-prepare stands in for it (dvr-prepare makes holds and title cards from the "
                "manifest); black is planned",
            )
        frames = max(1, ctx.frames(shot.planned_s, f"planned_s of shot {shot.shot_id!r}"))
        if target is not None and 0 < abs(frames - target) <= SNAP_FRAMES:
            frames = target
        segment = Segment(
            kind="gap",
            shot_id=shot.shot_id,
            scene_id=shot.scene_id,
            start_frame=start,
            frames=frames,
            reason=why.reason,
            wanted_fallback=wished,
            key=shot.key,
        )
        ctx.check_position(segment.end_frame, f"the end of the gap of shot {shot.shot_id!r}")
        note = (
            f"status {shot.status}; {why.reason}: {why.detail}; criticality "
            f"{shot.criticality}; wanted fallback {shot.fallback}"
        )
        ctx.mark(Marker(start, "Red", f"GAP {shot.shot_id}", note, frames))
        LOG.debug("shot %s: gap of %d frames at %d (%s)", shot.shot_id, frames, start, why.reason)
        return segment

    def _dissolved(
        self, shot: Shot, before: Segment, segment: Segment, media: dict[str, MediaFile]
    ) -> Segment:
        """The segment with the dissolve its shot asks for, centred on the cut, as long as the
        frames both takes hold past their windows allow; a cut with a warning otherwise."""
        if before.media_key is None or before.source_out is None or segment.source_in is None:
            self._cut(shot, "a dissolve needs a take on both sides of the cut")
            return segment
        head = segment.source_in
        tail = (media[before.media_key].frames or 0) - before.source_out
        wanted = self._ctx.frames(DISSOLVE_S, "the length of a dissolve")
        # n // 2 frames lie before the cut, from the next take's head; n - n // 2 after it.
        frames = min(wanted, 2 * head + 1, 2 * tail, 2 * before.frames + 1, 2 * segment.frames)
        if frames < 2:
            self._cut(
                shot,
                f"the takes hold {head} frame(s) before the window of {shot.shot_id} and {tail} "
                f"after the window of {before.shot_id}, too few to dissolve over",
            )
            return segment
        if frames < wanted:
            LOG.info("shot %s: the dissolve is %d frames, as the takes allow", shot.shot_id, frames)
        return replace(segment, dissolve_in=frames)

    def _cut(self, shot: Shot, why: str) -> None:
        self._ctx.warn(
            "transition_not_applied",
            f"{shot.pointer}/transition_in",
            f"shot {shot.shot_id} asks for a dissolve and the conform cuts: {why}",
        )
