"""Lays the inserts over the pictures: where each starts, on which track, and whether it fits."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import replace

from dvrkit.conform_files import Unusable
from dvrkit.conform_lanes import first_fit_lanes
from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Shot
from dvrkit.conform_pictures import PictureChooser, PlacedPicture
from dvrkit.conform_run import RunContext
from dvrkit.conform_values import (
    FIRST_INSERT_TRACK,
    FIRST_STEM_TRACK,
    AudioTrack,
    InsertPlacement,
    Marker,
    MediaFile,
    Skipped,
)

LOG = logging.getLogger(__name__)

PICTURE_SOUND_TRACK = 1
_NO_SOUND = {
    "add": "nothing is added",
    "own": "the sound under it is cut and the gap stays silent",
    "duck": "nothing is added, and the stems under it are to be lowered for its span all the same",
}


class InsertPlacer:
    """Places inserts over a layout; one that cannot be placed is left out and the pictures
    under it show, never a black gap or a hold."""

    def __init__(self, ctx: RunContext, chooser: PictureChooser) -> None:
        self._ctx = ctx
        self._chooser = chooser

    def place(self, layout: PictureLayout, inserts: Iterable[Shot]) -> PictureLayout:
        """The layout with the inserts added; `inserts` come in the order they stack in."""
        placed: list[InsertPlacement] = []
        left_out: list[Skipped] = []
        media: dict[str, MediaFile] = {}
        for shot in inserts:
            if not shot.is_insert:
                raise ValueError(
                    f"shot {shot.shot_id!r} is no insert, and has no place over others"
                )
            outcome = self._place_one(layout, shot, placed)
            if isinstance(outcome, Skipped):
                left_out.append(outcome)
                continue
            insert, file = outcome
            placed.append(insert)
            media[file.key] = file
        LOG.info("placed %d insert(s), left out %d", len(placed), len(left_out))
        return replace(
            layout,
            inserts=tuple(sorted(placed, key=lambda item: (item.start_frame, item.track))),
            skipped=(*layout.skipped, *left_out),
            media={**layout.media, **media},
        )

    def _place_one(
        self, layout: PictureLayout, shot: Shot, placed: Sequence[InsertPlacement]
    ) -> tuple[InsertPlacement, MediaFile] | Skipped:
        start = self._start(layout, shot)
        if isinstance(start, Skipped):
            return start
        room = layout.length - start
        if room <= 0:
            return self._left_out(
                shot,
                "insert_past_end",
                f"it starts at frame {start}, at or after the end of the pictures at frame "
                f"{layout.length}",
            )
        picture = self._chooser.choose(shot)
        if isinstance(picture, Unusable):
            return self._left_out(shot, picture.reason, picture.detail)
        source_out = picture.source_in + min(picture.frames, room)
        if picture.frames > room:
            self._ctx.warn(
                "insert_trimmed",
                shot.pointer,
                f"insert {shot.shot_id} runs past the last picture and is cut at frame "
                f"{layout.length}",
            )
        insert, file = self._insert(shot, picture, start, source_out, placed)
        self._warn_over_sound(layout, shot, insert, file)
        return insert, file

    def _start(self, layout: PictureLayout, shot: Shot) -> int | Skipped:
        """The first frame of an insert: its anchor's start and `at_s` after it."""
        anchor = str(shot.insert_over)
        segment = layout.segment_of(anchor)
        if segment is None:
            if layout.was_skipped(anchor):
                return self._left_out(shot, "anchor_skipped", f"its anchor {anchor} was skipped")
            raise ValueError(
                f"insert {shot.shot_id!r} is anchored to {anchor!r}, which the layout lacks"
            )
        return segment.start_frame + self._ctx.frames(shot.at_s, f"at_s of insert {shot.shot_id!r}")

    def _insert(
        self,
        shot: Shot,
        picture: PlacedPicture,
        start: int,
        source_out: int,
        placed: Sequence[InsertPlacement],
    ) -> tuple[InsertPlacement, MediaFile]:
        key = f"shot:{shot.shot_id}"
        frames = source_out - picture.source_in
        file = picture.candidate.media_file(key)
        insert = InsertPlacement(
            shot_id=shot.shot_id,
            scene_id=shot.scene_id,
            media_key=key,
            track=_track_above(placed, start, start + frames),
            start_frame=start,
            frames=frames,
            source_in=picture.source_in,
            source_out=source_out,
            sound=shot.insert_sound,
            sound_track=self._picture_sound_track(shot, file),
            key=shot.key,
        )
        self._ctx.check_position(insert.end_frame, f"the end of insert {shot.shot_id!r}")
        if self._ctx.settings.shot_markers:
            note = (
                f"insert over {shot.insert_over} at {shot.at_s:g} s, scene {shot.scene_id}, "
                f"planned {shot.planned_s:g} s"
            )
            self._ctx.mark(Marker(start, "Blue", shot.shot_id, note, frames))
        LOG.debug("insert %s: %d frames at %d on V%d", shot.shot_id, frames, start, insert.track)
        return insert, file

    def _picture_sound_track(self, shot: Shot, file: MediaFile) -> int | None:
        """A1 for an `own` insert with sound; an `add` or `duck` one gets its lane after the stems
        do."""
        if shot.insert_sound == "under":
            return None
        if not file.has_audio:
            self._ctx.warn(
                "insert_no_sound",
                shot.pointer,
                f"insert {shot.shot_id} is {shot.insert_sound} and its file has no sound; "
                + _NO_SOUND[shot.insert_sound],
            )
            return None
        return PICTURE_SOUND_TRACK if shot.insert_sound == "own" else None

    def _warn_over_sound(
        self, layout: PictureLayout, shot: Shot, insert: InsertPlacement, file: MediaFile
    ) -> None:
        """An `add` insert plays beside A1, so over a take whose own sound plays both are heard;
        a muted take, or one without sound, leaves it alone."""
        if insert.sound != "add" or not file.has_audio:
            return
        heard = [
            segment.shot_id
            for segment in layout.segments
            if segment.media_key is not None
            and layout.media[segment.media_key].has_audio
            and segment.muted is not True
            and segment.start_frame < insert.end_frame
            and insert.start_frame < segment.end_frame
        ]
        if heard:
            self._ctx.warn(
                "add_over_sound",
                shot.pointer,
                f"insert {shot.shot_id} adds its sound over the sound of {', '.join(heard)}, "
                "which plays on: both are heard (own plays the insert instead)",
            )

    def _left_out(self, shot: Shot, reason: str, detail: str) -> Skipped:
        if shot.criticality == "must":
            self._ctx.fail(
                "must_unavailable",
                shot.pointer,
                f"insert {shot.shot_id} must be in the film and has no place: {reason}, {detail}",
            )
        else:
            self._ctx.warn(
                reason,
                shot.pointer,
                f"insert {shot.shot_id} is left out ({detail}); the pictures under it show",
            )
        LOG.debug("insert %s: left out (%s)", shot.shot_id, reason)
        return Skipped(shot.shot_id, shot.scene_id, reason, insert=True)


def _track_above(placed: Sequence[InsertPlacement], start: int, end: int) -> int:
    """V2, or the track over every earlier insert that overlaps, so that a later insert covers
    an earlier one; where first-fit alone would slip it under one, it goes higher."""
    overlapping = [
        insert.track for insert in placed if insert.start_frame < end and start < insert.end_frame
    ]
    return max(FIRST_INSERT_TRACK, max(overlapping, default=0) + 1)


def give_sound_lanes(
    layout: PictureLayout, stem_tracks: Sequence[AudioTrack]
) -> tuple[tuple[InsertPlacement, ...], tuple[AudioTrack, ...]]:
    """The inserts with the audio track of the sound they add, and the lanes that takes.

    Overlapping `add` and `duck` inserts each get a lane after the stem tracks, lowest free first.
    """
    adding = [
        insert
        for insert in layout.inserts
        if insert.on_lane and layout.media[insert.media_key].has_audio
    ]
    if not adding:
        return layout.inserts, ()
    first = max((track.index for track in stem_tracks), default=FIRST_STEM_TRACK - 1) + 1
    lanes, count = first_fit_lanes([(insert.start_frame, insert.end_frame) for insert in adding])
    track_of = {insert.shot_id: first + lane for insert, lane in zip(adding, lanes, strict=True)}
    LOG.info("%d insert(s) add their sound on %d lane(s) from A%d", len(adding), count, first)
    inserts = tuple(
        replace(insert, sound_track=track_of[insert.shot_id])
        if insert.shot_id in track_of
        else insert
        for insert in layout.inserts
    )
    return inserts, tuple(AudioTrack(first + lane, "insert", lane) for lane in range(count))
