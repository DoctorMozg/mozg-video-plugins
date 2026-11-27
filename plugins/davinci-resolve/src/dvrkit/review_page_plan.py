"""A conform plan as the tracks of the review page: what Resolve will be given, gaps included."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dvrkit.conform_describe import PLACES_SHOWN, by_code
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_sound import picture_sound
from dvrkit.conform_values import Segment
from dvrkit.manifest_checks import Finding
from dvrkit.report import capped, quoted
from dvrkit.review_page_links import FileLinks
from dvrkit.review_page_values import (
    Clip,
    Need,
    NeedLevel,
    Timeline,
    TimelineDraft,
    Track,
    seconds_of,
)

LOG = logging.getLogger(__name__)

# The planner points at the shot a finding is about as /shots/N, N counting from 0 in the manifest.
_SHOT_POINTER = re.compile(r"/shots/([0-9]+)(?:/|$)")


class _Placed(Protocol):
    """What the pictures, the inserts, the stems and the pieces of A1 of a plan share."""

    @property
    def media_key(self) -> str: ...

    @property
    def start_frame(self) -> int: ...

    @property
    def end_frame(self) -> int: ...

    @property
    def source_in(self) -> int: ...


@dataclass(frozen=True)
class _Picture:
    """A shot segment that has a file; the segment itself may be a gap, which has none."""

    media_key: str
    start_frame: int
    end_frame: int
    source_in: int


class PlanTimeline:
    """Reads a plan into tracks: V1 for the shots, V2 and up for inserts, A1 for the sound of the
    pictures and A2 and up for the stems and the sound that inserts add.
    """

    def __init__(self, plan: ConformPlan, links: FileLinks, shot_ids: Sequence[str]) -> None:
        if not isinstance(plan, ConformPlan):
            raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
        if not isinstance(links, FileLinks):
            raise ValueError(f"links must be FileLinks, got {quoted(links)}")
        self._plan = plan
        self._links = links
        self._shot_ids = tuple(shot_ids)
        self._media = {item.key: item for item in plan.media}
        self._fps = plan.project.timeline_fps
        # One need for a file however many clips use it.
        self._missing: dict[Path, Need] = {}

    def draft(self) -> TimelineDraft:
        """The timeline, and the needs: what the planner found, then the files that are gone."""
        plan = self._plan
        tracks = (*self._video_tracks(), *self._audio_tracks())
        timeline = Timeline(
            name=plan.project.name or plan.manifest.manifest_id,
            fps=self._fps,
            duration_s=seconds_of(plan.length, self._fps),
            tracks=tracks,
        )
        found = [self._finding_need(group) for group in by_code(plan.findings)]
        needs = (*found, *self._missing.values())
        LOG.info(
            "plan timeline: %d track(s), %d need(s), %d finding(s) folded by code",
            len(tracks),
            len(needs),
            len(plan.findings),
        )
        return TimelineDraft(timeline, needs)

    def _video_tracks(self) -> list[Track]:
        main = Track("V1", tuple(self._segment_clip(segment) for segment in self._plan.segments))
        above: dict[int, list[Clip]] = {}
        for insert in self._plan.inserts:
            above.setdefault(insert.track, []).append(self._clip(insert, insert.shot_id))
        # Top first, as an editor stacks them.
        upper = [
            Track(f"V{number}", tuple(above[number])) for number in sorted(above, reverse=True)
        ]
        return [*upper, main]

    def _segment_clip(self, segment: Segment) -> Clip:
        picture = _picture_of(segment)
        if picture is None:
            return Clip(
                label=f"{segment.shot_id} gap",
                shot=segment.shot_id,
                start_s=seconds_of(segment.start_frame, self._fps),
                end_s=seconds_of(segment.end_frame, self._fps),
                state="gap",
            )
        return self._clip(picture, segment.shot_id)

    def _audio_tracks(self) -> list[Track]:
        plan = self._plan
        tracks: list[Track] = []
        pictures = self._picture_sound()
        if pictures:
            tracks.append(Track("A1", tuple(pictures)))
        for track in plan.audio_tracks:
            clips = [self._clip(stem) for stem in plan.stems if stem.track == track.index]
            clips += [
                self._clip(insert, insert.shot_id)
                for insert in plan.inserts
                if insert.on_lane and insert.sound_track == track.index
            ]
            tracks.append(Track(f"A{track.index}", tuple(sorted(clips, key=_by_start))))
        return tracks

    def _picture_sound(self) -> list[Clip]:
        """A1: the sound of each picture that has some, cut where an own insert plays instead."""
        heard = picture_sound(self._plan)
        clips: list[Clip] = []
        for segment in self._plan.segments:
            picture = _picture_of(segment)
            if picture is None or segment.shot_id in heard.split:
                continue
            if self._media[picture.media_key].has_audio:
                clips.append(self._clip(picture, segment.shot_id))
        clips += [self._clip(piece, piece.owner, piece.muted) for piece in heard.pieces]
        return sorted(clips, key=_by_start)

    def _clip(self, placed: _Placed, shot: str | None = None, muted: bool = False) -> Clip:
        path = Path(self._media[placed.media_key].path)
        file = self._links.link(path)
        if file is None:
            self._note_missing(path, shot)
        # The contract's clip has no muted flag, so the label says it; else it reads as playing.
        return Clip(
            label=f"{path.stem} (own sound muted)" if muted else path.stem,
            shot=shot,
            start_s=seconds_of(placed.start_frame, self._fps),
            end_s=seconds_of(placed.end_frame, self._fps),
            file=file,
            in_s=seconds_of(placed.source_in, self._fps),
        )

    def _note_missing(self, path: Path, shot: str | None) -> None:
        if path in self._missing:
            return
        owner = "" if shot is None else f" of {shot}"
        self._missing[path] = Need(
            "error",
            f"The file {path.name}{owner} is missing on disk, so the page cannot play it.",
            shot=shot,
        )

    def _finding_need(self, group: tuple[Finding, ...]) -> Need:
        """One need per code; several findings name their shots or places instead of one shot."""
        first = group[0]
        level: NeedLevel = "error" if first.level == "fail" else "warning"
        if len(group) == 1:
            shot = self._shot_at(first.path)
            return Need(level, first.message, rule=first.code, shot=shot, where=first.path or None)
        places = list(dict.fromkeys(self._place_of(finding) for finding in group))
        text = f"{first.message} ({len(group)} in all, at {capped(places, PLACES_SHOWN)})"
        return Need(level, text, rule=first.code)

    def _place_of(self, finding: Finding) -> str:
        return self._shot_at(finding.path) or finding.path or "(plan)"

    def _shot_at(self, pointer: str) -> str | None:
        found = _SHOT_POINTER.match(pointer)
        if found is None:
            return None
        number = int(found.group(1))
        return self._shot_ids[number] if number < len(self._shot_ids) else None


def _picture_of(segment: Segment) -> _Picture | None:
    if segment.media_key is None or segment.source_in is None:
        return None
    return _Picture(segment.media_key, segment.start_frame, segment.end_frame, segment.source_in)


def _by_start(clip: Clip) -> float:
    return clip.start_s
