"""How AppendToTimeline places clips and cues, as the sweep saw it; the rest is "not measured"."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from resolve_fakes.items import FakeItem
from resolve_fakes.timeline import (
    DEFAULT_STILL_SECONDS,
    FakeClip,
    FakeTimeline,
    FakeTimelineClip,
    SubtitleCue,
)

_CUE = re.compile(
    r"\d+\n(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})\n(.+?)(?:\n\n|\Z)",
    re.DOTALL,
)
# A cue's line break reads back as the Unicode line separator (sandbox sweep, a two-line cue).
LINE_BREAK = "\N{LINE SEPARATOR}"
PICTURE_AND_SOUND = ("video", "audio")


def _seconds(hours: str, minutes: str, seconds: str, millis: str) -> float:
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def parse_srt(text: str) -> tuple[SubtitleCue, ...]:
    """The cues of the SRT text `dvrkit.srt` writes: blocks of a number, a time line and text."""
    cues = []
    for found in _CUE.finditer(text.replace("\r\n", "\n")):
        groups = found.groups()
        cues.append(
            SubtitleCue(_seconds(*groups[:4]), _seconds(*groups[4:8]), groups[8].strip("\n"))
        )
    return tuple(cues)


class MeasuredPlacer:
    """Appends to one timeline; `notify` hears of every item as it lands."""

    def __init__(self, timeline: FakeTimeline, notify: Callable[[FakeItem], None]) -> None:
        self._timeline = timeline
        self._notify = notify

    def append(self, info: dict[str, Any] | FakeClip) -> list[FakeItem]:
        """A bare pool item is an SRT (sandbox sweep); a dict places a video or a sound file."""
        if isinstance(info, FakeClip):
            return self._cues(info)
        clip = info["mediaPoolItem"]
        if isinstance(clip, FakeTimelineClip):
            return self._nested(clip, info)
        if not isinstance(clip, FakeClip) or clip.cues is not None:
            raise AssertionError("not measured: a dict append of anything but a video or a sound")
        kinds = self._kinds(clip, info.get("mediaType"))
        if clip.video is not None and clip.video.still:
            first, last = self._still_range(clip)
            start = self._frame(info, "recordFrame")
        else:
            first, last, start = (
                self._frame(info, key) for key in ("startFrame", "endFrame", "recordFrame")
            )
        if last <= first:
            # Measured: an empty range answers None and a reversed one [None] (sandbox sweep).
            raise AssertionError("not modelled: an append of an empty or reversed range")
        created = [
            self._place(kind, self._track(kind, kinds, info), start, (first, last), clip.name)
            for kind in kinds
        ]
        if kinds == PICTURE_AND_SOUND:
            # The picture and its sound are linked as in the UI; GetLinkedItems marks it UNTESTED.
            self._timeline.linked.append(created)
        # Measured: with picture and sound together the call returns the video items only.
        return [item for item in created if item.kind == "video"] or created

    def _still_range(self, clip: FakeClip) -> tuple[int, int]:
        """A still ignores startFrame and endFrame: its marks give the length, else a default
        (sandbox 2026-11-06)."""
        if clip.marks is None:
            return 0, DEFAULT_STILL_SECONDS * self._timeline.fps
        return 0, clip.marks[1] - clip.marks[0] + 1

    def _nested(self, clip: FakeTimelineClip, info: dict[str, Any]) -> list[FakeItem]:
        """A timeline appended as a picture lasts as long as that timeline (sandbox 2026-11-06)."""
        if info.get("mediaType") != 1:
            raise AssertionError("not measured: a nested timeline appended with its sound")
        length = clip.frames
        start = self._frame(info, "recordFrame")
        track = self._track("video", ("video",), info)
        return [self._place("video", track, start, (0, length), clip.name)]

    @staticmethod
    def _frame(info: dict[str, Any], key: str) -> int:
        if key not in info:
            raise AssertionError(f"not measured: an append without {key}")
        return int(info[key])

    @staticmethod
    def _kinds(clip: FakeClip, media_type: object) -> tuple[str, ...]:
        """mediaType 1 is the picture, 2 the sound, none both (sandbox sweep, two runs)."""
        if clip.video is None:
            if media_type == 1:
                raise AssertionError("not measured: the picture of a sound file")
            return ("audio",)
        if media_type is None:
            return PICTURE_AND_SOUND if clip.video.sound else ("video",)
        if media_type == 1:
            return ("video",)
        if media_type == 2 and clip.video.sound:
            return ("audio",)
        raise AssertionError(f"not measured: mediaType {media_type!r} for this video file")

    def _track(self, kind: str, kinds: tuple[str, ...], info: dict[str, Any]) -> int:
        requested = int(info.get("trackIndex", 1))
        tracks = self._timeline.tracks
        if kind == "video":
            # Measured: a track that does not exist puts the clip on V1 and adds none
            # (sandbox sweep, trackIndex 2 with one video track).
            return requested if 1 <= requested <= tracks["video"] else 1
        if kinds == PICTURE_AND_SOUND:
            # Measured: the sound of a picture lands on A1, whatever video track the picture is on.
            return 1
        if not 1 <= requested <= tracks["audio"]:
            raise AssertionError(
                f"not measured: a sound on audio track {requested}, which is absent"
            )
        return requested

    def _place(
        self, kind: str, track: int, start: int, source: tuple[int, int], name: str
    ) -> FakeItem:
        """Overlaps are trimmed, the later item losing its head (sandbox sweep, which read start
        and duration only; the source shift is the ledger's wording)."""
        first, last = source
        end = start + last - first
        over = [
            item
            for item in self._timeline.items
            if item.kind == kind and item.track == track and item.start < end and start < item.end
        ]
        if over:
            if any(item.start >= start for item in over):
                raise AssertionError("not measured: an item that starts at or before one it meets")
            moved = max(item.end for item in over)
            if moved >= end:
                raise AssertionError("not measured: an item that ends inside the one before it")
            first, start = first + moved - start, moved
        return self._land(FakeItem(self._timeline, kind, track, start, end, (first, last), name))

    def _land(self, item: FakeItem) -> FakeItem:
        self._timeline.add(item)
        self._notify(item)
        return item

    def _cues(self, clip: FakeClip) -> list[FakeItem]:
        """Cues keep their own times on an empty timeline and queue after the last clip on any
        other (sandbox sweep); the call answers a list of one object whatever the cue count."""
        timeline = self._timeline
        if clip.cues is None:
            raise AssertionError("not measured: a bare pool item that is not an SRT")
        if timeline.tracks["subtitle"] < 1:
            raise AssertionError("not measured: an SRT appended before the subtitle track exists")
        base = timeline.GetEndFrame()
        items = [
            self._land(
                FakeItem(
                    timeline,
                    "subtitle",
                    1,
                    base + round(cue.start_s * timeline.fps),
                    base + round(cue.end_s * timeline.fps),
                    (0, 0),
                    cue.text.replace("\n", LINE_BREAK),
                )
            )
            for cue in clip.cues
        ]
        return items[:1]
