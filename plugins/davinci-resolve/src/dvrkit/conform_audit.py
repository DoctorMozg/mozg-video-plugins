"""Reads a built timeline back and compares it with the plan, one finding per difference.

Pictures, inserts, their sound (a muted take switched off included), stems, the fit and the file
each clip plays are failures; captions, markers, dissolves, the length of the timeline and a file
Resolve does not name only warn.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from dvrkit.audio_items import ExpectedItem, ExpectedTrack, audio_problems
from dvrkit.conform_audio import track_sounds
from dvrkit.conform_model import SCALING_SETTING, ConformPlan
from dvrkit.conform_run import shown_path
from dvrkit.conform_sound import picture_sound
from dvrkit.conform_values import InsertPlacement, LogoPlacement, TitlePlacement
from dvrkit.manifest_checks import Finding
from dvrkit.report import quoted
from dvrkit.stage import same_setting
from dvrkit.track_items import clips_on, items_in_track, placed_items, whole
from dvrkit.validate import require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline, TimelineItem

LOG = logging.getLogger(__name__)

# Resolve turns an SRT time into a frame with a rounding of its own, so a cue may move this far.
CAPTION_TOLERANCE = 1
SOUND_OF_PICTURES = "A1 (sound of the pictures)"


class _Settings(Protocol):
    """GetSetting works on a timeline in Resolve, but the stub lacks it."""

    def GetSetting(self, key: str) -> object: ...


@dataclass(frozen=True)
class PlacedShot:
    """A shot of the plan that has a picture, with the place of its segment in the plan."""

    pointer: str
    shot_id: str
    media_key: str
    source_in: int
    source_out: int
    start_frame: int
    frames: int


def _file_of(clip: TimelineItem) -> str | None:
    """The file of a clip as its pool item names it; None when Resolve names none."""
    source = clip.GetMediaPoolItem()
    path = None if source is None else source.GetClipProperty("File Path")
    return path if isinstance(path, str) and path else None


def require_plan(plan: object) -> ConformPlan:
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    return plan


def placed_shots(plan: ConformPlan) -> tuple[PlacedShot, ...]:
    """The segments that carry a picture, in time order; a gap has nothing to place."""
    shots = []
    for number, segment in enumerate(require_plan(plan).segments):
        if segment.kind != "shot":
            continue
        if segment.media_key is None or segment.source_in is None or segment.source_out is None:
            raise ValueError(f"shot segment {segment.shot_id!r} lacks a file or a source range")
        shots.append(
            PlacedShot(
                pointer=f"/segments/{number}",
                shot_id=segment.shot_id,
                media_key=segment.media_key,
                source_in=segment.source_in,
                source_out=segment.source_out,
                start_frame=segment.start_frame,
                frames=segment.frames,
            )
        )
    return tuple(shots)


@dataclass(frozen=True)
class AuditScope:
    """What the build did that the audit has to find again: the start, the captions, the markers."""

    origin: int
    captions: bool
    markers: tuple[int, ...]

    def __post_init__(self) -> None:
        require_whole(self.origin, "origin")
        if not isinstance(self.captions, bool):
            raise ValueError(f"captions must be true or false, got {quoted(self.captions)}")
        object.__setattr__(self, "markers", tuple(self.markers))


class TimelineAuditor:
    """Compares one built timeline with its plan; `scope` says which optional parts exist."""

    def __init__(self, plan: ConformPlan, scope: AuditScope) -> None:
        require_plan(plan)
        if not isinstance(scope, AuditScope):
            raise ValueError(f"scope must be an AuditScope, got {quoted(scope)}")
        self._plan = plan
        self._scope = scope
        self._has_sound = {item.key for item in plan.media if item.has_audio}
        self._sound = picture_sound(plan)
        # A track whose channels are unknown or mixed keeps its layout unread; the build refuses it.
        self._channels = {
            sound.track: sound.channels[0]
            for sound in track_sounds(plan)
            if sound.problem() is None
        }

    def audit(self, timeline: Timeline) -> tuple[Finding, ...]:
        findings = (
            *self._fit(timeline),
            *self._pictures(timeline),
            *self._length(timeline),
            *self._media(timeline),
            *self._dissolves(timeline),
            *self._graphics(timeline),
            *self._sounds(timeline),
            *self._captions(timeline),
            *self._markers(timeline),
        )
        failures = sum(1 for finding in findings if finding.level == "fail")
        LOG.info("audit: %d failure(s), %d warning(s)", failures, len(findings) - failures)
        return findings

    def _fit(self, timeline: Timeline) -> list[Finding]:
        """The scaling the build set and read back, read again: a save could drop it."""
        wanted = dict(self._plan.settings).get(SCALING_SETTING)
        if wanted is None:
            return []
        read = cast(_Settings, timeline).GetSetting(SCALING_SETTING)
        if same_setting(read, wanted):
            return []
        fit = self._plan.project.fit
        message = f"the timeline reads {SCALING_SETTING}={read!r}, the fit {fit} sets {wanted!r}"
        return [Finding("fail", "fit_differs", "/project/fit", message)]

    def _length(self, timeline: Timeline) -> list[Finding]:
        """The timeline ends where the plan does; a gap at the end holds no clip, so a timeline
        whose plan ends in one falls short and a render of it stops early."""
        wanted = self._plan.totals.frames
        end = whole(timeline.GetEndFrame())
        if end is None:
            return [Finding("warn", "timeline_length", "", "the timeline reports no end frame")]
        read = end - self._scope.origin
        if read == wanted:
            return []
        note = ""
        tail = list(takewhile(lambda segment: segment.kind == "gap", reversed(self._plan.segments)))
        if tail and read == tail[-1].start_frame:
            gaps = ", ".join(segment.shot_id for segment in reversed(tail))
            note = f": the gap {gaps} at its end holds no clip, so a render stops at frame {read}"
        message = f"the timeline runs {read} frames, the plan {wanted}{note}"
        return [Finding("warn", "timeline_length", "", message)]

    def _media(self, timeline: Timeline) -> list[Finding]:
        """Each clip at a place the plan names plays the plan's file; a missing clip is the
        finding of its own row. How Resolve spells a path it imported is UNTESTED."""
        paths = {item.key: item.path for item in self._plan.media}
        found: list[Finding] = []
        for placed in placed_items(timeline, self._plan):
            label, wanted = placed.planned.key.label, paths[placed.planned.media_key]
            read = _file_of(placed.clip)
            if read is None:
                message = f"{label}: Resolve names no file for the clip, so its file is unchecked"
                found.append(Finding("warn", "media_unread", "", message))
            elif os.path.normpath(read) != os.path.normpath(wanted):
                shown = f"{shown_path(Path(read))}, the plan says {shown_path(Path(wanted))}"
                message = f"{label} plays {shown}"
                found.append(Finding("fail", "media_identity", "", message))
        return found

    def _pictures(self, timeline: Timeline) -> list[Finding]:
        found: list[Finding] = []
        tracks = whole(timeline.GetTrackCount("video"))
        wanted = self._plan.video_tracks
        if tracks != wanted:
            found.append(
                Finding(
                    "fail",
                    "video_track_count",
                    "",
                    f"the timeline has {tracks} video tracks, the plan needs {wanted}",
                )
            )
        origin = self._scope.origin
        placed: dict[int, TimelineItem] = {}
        for item in clips_on(timeline, "video", 1):
            start = whole(item.GetStart())
            if start is None:
                found.append(
                    Finding("fail", "picture_unreadable", "", "V1 holds an item with no start")
                )
            else:
                placed[start - origin] = item
        for shot in placed_shots(self._plan):
            if shot.start_frame in placed:
                found += self._picture_problems(placed.pop(shot.start_frame), shot)
            else:
                found.append(
                    Finding(
                        "fail",
                        "picture_missing",
                        shot.pointer,
                        f"shot {shot.shot_id} is not on V1 at frame {shot.start_frame}",
                    )
                )
        found += [
            Finding(
                "fail",
                "picture_unexpected",
                "",
                f"V1 holds an item at frame {start} that the plan lacks",
            )
            for start in sorted(placed)
        ]
        return found + self._inserts(timeline)

    def _inserts(self, timeline: Timeline) -> list[Finding]:
        """Each insert on its own track at its own frame; any other item above V1 is unexpected."""
        found: list[Finding] = []
        origin = self._scope.origin
        for track in range(2, max((i.track for i in self._plan.inserts), default=1) + 1):
            placed = {
                start - origin: item
                for item in clips_on(timeline, "video", track)
                if (start := whole(item.GetStart())) is not None
            }
            for number, insert in enumerate(self._plan.inserts):
                if insert.track != track:
                    continue
                pointer = f"/inserts/{number}"
                item = placed.pop(insert.start_frame, None)
                if item is None:
                    found.append(
                        Finding(
                            "fail",
                            "insert_missing",
                            pointer,
                            f"insert {insert.shot_id} is not on V{track} at frame "
                            f"{insert.start_frame}",
                        )
                    )
                else:
                    found += self._insert_problems(item, insert, pointer)
            found += [
                Finding(
                    "fail",
                    "insert_unexpected",
                    "",
                    f"V{track} holds an item at frame {start} that the plan lacks",
                )
                for start in sorted(placed)
            ]
        return found

    def _graphics(self, timeline: Timeline) -> list[Finding]:
        """Each logo and title on its track at its frame with its length."""
        found: list[Finding] = []
        groups: tuple[tuple[str, Sequence[LogoPlacement | TitlePlacement]], ...] = (
            ("logos", self._plan.logos),
            ("titles", self._plan.titles),
        )
        for key, graphics in groups:
            for number, graphic in enumerate(graphics):
                pointer, what = f"/{key}/{number}", f"{key[:-1]} {graphic.cue_id}"
                at = self._scope.origin + graphic.start_frame
                items = [
                    item
                    for item in clips_on(timeline, "video", graphic.track)
                    if whole(item.GetStart()) == at
                ]
                if not items:
                    message = f"{what} is not on V{graphic.track} at frame {graphic.start_frame}"
                    found.append(Finding("fail", "graphic_missing", pointer, message))
                elif whole(items[0].GetDuration()) != graphic.frames:
                    message = (
                        f"{what} lasts {whole(items[0].GetDuration())} frames on "
                        f"V{graphic.track}, the plan says {graphic.frames}"
                    )
                    found.append(Finding("fail", "graphic_length", pointer, message))
        return found

    @staticmethod
    def _insert_problems(
        item: TimelineItem, insert: InsertPlacement, pointer: str
    ) -> list[Finding]:
        found: list[Finding] = []
        length = whole(item.GetDuration())
        if length != insert.frames:
            found.append(
                Finding(
                    "fail",
                    "insert_length",
                    pointer,
                    f"insert {insert.shot_id} lasts {length} frames on V{insert.track}, "
                    f"the plan says {insert.frames}",
                )
            )
        source = whole(item.GetSourceStartFrame())
        if source != insert.source_in:
            found.append(
                Finding(
                    "fail",
                    "insert_source",
                    pointer,
                    f"insert {insert.shot_id} starts at source frame {source}, "
                    f"the plan says {insert.source_in}",
                )
            )
        return found

    @staticmethod
    def _picture_problems(item: TimelineItem, shot: PlacedShot) -> list[Finding]:
        found: list[Finding] = []
        length = whole(item.GetDuration())
        if length != shot.frames:
            found.append(
                Finding(
                    "fail",
                    "picture_length",
                    shot.pointer,
                    f"shot {shot.shot_id} lasts {length} frames on V1, the plan says {shot.frames}",
                )
            )
        source = whole(item.GetSourceStartFrame())
        if source != shot.source_in:
            found.append(
                Finding(
                    "fail",
                    "picture_source",
                    shot.pointer,
                    f"shot {shot.shot_id} starts at source frame {source}, "
                    f"the plan says {shot.source_in}",
                )
            )
        return found

    def _dissolves(self, timeline: Timeline) -> list[Finding]:
        """Each dissolve spans its cut as measured, n // 2 frames before it; Resolve may shorten
        one to the handles it has, so a difference warns."""
        origin = self._scope.origin
        spans = [
            (start - origin, end - origin)
            for item in items_in_track(timeline, "video", 1)
            if str(item.GetType()).lower() == "transition"
            and (start := whole(item.GetStart())) is not None
            and (end := whole(item.GetEnd())) is not None
        ]
        found: list[Finding] = []
        for number, segment in enumerate(self._plan.segments):
            frames = segment.dissolve_in
            if frames is None:
                continue
            cut, pointer = segment.start_frame, f"/segments/{number}/dissolve_in"
            planned = (cut - frames // 2, cut - frames // 2 + frames)
            read = next((span for span in spans if span[0] <= cut < span[1]), None)
            if read is None:
                found.append(
                    Finding(
                        "warn",
                        "dissolve_missing",
                        pointer,
                        f"no transition on V1 spans the cut into shot {segment.shot_id} "
                        f"at frame {cut}",
                    )
                )
                continue
            spans.remove(read)
            if read != planned:
                found.append(
                    Finding(
                        "warn",
                        "dissolve_span",
                        pointer,
                        f"the dissolve into shot {segment.shot_id} spans frames {read[0]} to "
                        f"{read[1]}, the plan says {planned[0]} to {planned[1]}",
                    )
                )
        found += [
            Finding(
                "warn",
                "dissolve_unexpected",
                "",
                f"V1 holds a transition from frame {start} to {end} that the plan lacks",
            )
            for start, end in spans
        ]
        return found

    def _expected_tracks(self) -> list[tuple[str, ExpectedTrack]]:
        """The audio tracks the plan describes, each with the JSON Pointer to name it by."""
        whole_sounds = (
            ExpectedItem(shot.start_frame, shot.frames)
            for shot in placed_shots(self._plan)
            if shot.media_key in self._has_sound and shot.shot_id not in self._sound.split
        )
        cut_sounds = (
            ExpectedItem(piece.start_frame, piece.frames, muted=piece.muted)
            for piece in self._sound.pieces
        )
        sounds = (*whole_sounds, *cut_sounds)
        tracks = [("/segments", ExpectedTrack(1, SOUND_OF_PICTURES, sounds, self._channels.get(1)))]
        for number, track in enumerate(self._plan.audio_tracks):
            items = tuple(
                ExpectedItem(stem.start_frame, stem.frames, stem.gain_db)
                for stem in self._plan.stems
                if stem.track == track.index
            ) + tuple(
                ExpectedItem(insert.start_frame, insert.frames)
                for insert in self._plan.inserts
                if insert.on_lane and insert.sound_track == track.index
            )
            name = f"A{track.index} ({track.kind})"
            channels = self._channels.get(track.index)
            expected = ExpectedTrack(track.index, name, items, channels)
            tracks.append((f"/audio_tracks/{number}", expected))
        return tracks

    def _sounds(self, timeline: Timeline) -> list[Finding]:
        origin = self._scope.origin
        found = [
            Finding("fail", "audio_mismatch", pointer, problem)
            for pointer, track in self._expected_tracks()
            for problem in audio_problems(timeline, origin, [track])
        ]
        # The calls above never read a track the plan lacks, so a clip could hide on one.
        top = max((track.index for track in self._plan.audio_tracks), default=1)
        found += [
            Finding("fail", "audio_mismatch", "", problem)
            for problem in audio_problems(timeline, origin, [], max_tracks=top)
        ]
        return found

    def _captions(self, timeline: Timeline) -> list[Finding]:
        if not self._scope.captions:
            return []
        wanted = self._plan.captions
        if whole(timeline.GetTrackCount("subtitle")) in (None, 0):
            return [
                Finding("warn", "caption_count", "/captions", "the timeline has no subtitle track")
            ]
        starts = sorted(
            start - self._scope.origin
            for item in items_in_track(timeline, "subtitle", 1)
            if (start := whole(item.GetStart())) is not None
        )
        if len(starts) != len(wanted):
            return [
                Finding(
                    "warn",
                    "caption_count",
                    "/captions",
                    f"the subtitle track holds {len(starts)} cue(s), the plan has {len(wanted)}",
                )
            ]
        return [
            Finding(
                "warn",
                "caption_start",
                f"/captions/{number}",
                f"caption {caption.cue_id} starts at frame {start}, "
                f"the plan says {caption.start_frame}",
            )
            for number, (caption, start) in enumerate(zip(wanted, starts, strict=True))
            if abs(start - caption.start_frame) > CAPTION_TOLERANCE
        ]

    def _markers(self, timeline: Timeline) -> list[Finding]:
        if not self._scope.markers:
            return []
        read = timeline.GetMarkers() or {}
        found: list[Finding] = []
        for number in self._scope.markers:
            marker = self._plan.markers[number]
            entry = read.get(marker.frame)
            pointer = f"/markers/{number}"
            if entry is None:
                found.append(
                    Finding("warn", "marker_missing", pointer, f"no marker at frame {marker.frame}")
                )
                continue
            wanted = {
                "color": marker.color,
                "name": marker.name,
                "note": marker.note,
                "duration": marker.duration,
            }
            differs = [key for key, value in wanted.items() if entry.get(key) != value]
            if differs:
                found.append(
                    Finding(
                        "warn",
                        "marker_differs",
                        pointer,
                        f"the marker at frame {marker.frame} differs in {', '.join(differs)}",
                    )
                )
        return found


def has_failed(findings: Sequence[Finding]) -> bool:
    return any(finding.level == "fail" for finding in findings)
