"""The values of the resolve section of the review page, named as its schema names them."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, get_args

from dvrkit.report import quoted
from dvrkit.validate import require_non_negative, require_positive, require_text

NeedLevel = Literal["error", "warning", "note"]
ClipState = Literal["placed", "gap"]

# Most serious first, which is the order the page lists what needs the person.
NEED_LEVELS: tuple[NeedLevel, ...] = get_args(NeedLevel)
CLIP_STATES: tuple[ClipState, ...] = get_args(ClipState)
_TRACK_NAME = re.compile(r"[VA][1-9][0-9]*")
SECONDS_DIGITS = 3


def tidy(value: float) -> int | float:
    """A whole number as an int, so that a document reads 24 and not 24.0."""
    return int(value) if float(value).is_integer() else value


def rounded_seconds(seconds: float) -> int | float:
    """Seconds on the timeline to the millisecond, a whole number of them as an int."""
    return tidy(round(seconds, SECONDS_DIGITS))


def seconds_of(frames: int, fps: float) -> int | float:
    """Frames as seconds from the start of the timeline."""
    return rounded_seconds(frames / require_positive(fps, "fps"))


def present(members: Mapping[str, object]) -> dict[str, object]:
    """The members that have a value: the schema leaves a missing one out and refuses a null."""
    return {key: value for key, value in members.items() if value is not None}


@dataclass(frozen=True)
class Need:
    """One thing the person at the gate must look at; the page lists the writers' needs as given."""

    level: NeedLevel
    text: str
    rule: str | None = None
    shot: str | None = None
    where: str | None = None

    def __post_init__(self) -> None:
        if self.level not in NEED_LEVELS:
            raise ValueError(f"level must be one of {', '.join(NEED_LEVELS)}, got {self.level!r}")
        require_text(self.text, "text")

    def as_dict(self) -> dict[str, object]:
        return present(
            {
                "level": self.level,
                "text": self.text,
                "rule": self.rule,
                "shot": self.shot,
                "where": self.where,
            }
        )


@dataclass(frozen=True)
class Clip:
    """A clip of a track, or the gap the conform fills in place of a shot with no picture."""

    label: str
    start_s: float
    end_s: float
    state: ClipState = "placed"
    shot: str | None = None
    file: str | None = None
    in_s: float | None = None

    def __post_init__(self) -> None:
        require_text(self.label, "label")
        require_non_negative(self.start_s, "start_s")
        require_non_negative(self.end_s, "end_s")
        if self.end_s < self.start_s:
            raise ValueError(f"clip {self.label!r} ends at {self.end_s} s, before it starts")
        if self.state not in CLIP_STATES:
            raise ValueError(f"state must be one of {', '.join(CLIP_STATES)}, got {self.state!r}")
        if self.state == "gap" and (self.file is not None or self.in_s is not None):
            raise ValueError(f"gap {self.label!r} has no picture, so it names no file")

    def as_dict(self) -> dict[str, object]:
        return present(
            {
                "label": self.label,
                "shot": self.shot,
                "start_s": self.start_s,
                "end_s": self.end_s,
                "file": self.file,
                "in_s": self.in_s,
                "state": self.state,
            }
        )


@dataclass(frozen=True)
class Track:
    """A track as an editor names it: V1 and up for pictures, A1 and up for sound."""

    name: str
    clips: tuple[Clip, ...]

    def __post_init__(self) -> None:
        if _TRACK_NAME.fullmatch(self.name) is None:
            raise ValueError(
                f"a track is named V or A and a number from 1, got {quoted(self.name)}"
            )

    def as_dict(self) -> dict[str, object]:
        return {"name": self.name, "clips": [clip.as_dict() for clip in self.clips]}


@dataclass(frozen=True)
class Timeline:
    """The conform as tracks; the pictures set the duration, since an insert adds no time."""

    name: str | None
    fps: float
    duration_s: float
    tracks: tuple[Track, ...]

    def __post_init__(self) -> None:
        if self.name is not None:
            require_text(self.name, "name")
        require_positive(self.fps, "fps")
        require_non_negative(self.duration_s, "duration_s")

    def as_dict(self) -> dict[str, object]:
        return present(
            {
                "name": self.name,
                "fps": tidy(self.fps),
                "duration_s": self.duration_s,
                "tracks": [track.as_dict() for track in self.tracks],
            }
        )


@dataclass(frozen=True)
class TimelineDraft:
    """A timeline with the needs its source raised."""

    timeline: Timeline
    needs: tuple[Need, ...] = ()


@dataclass(frozen=True)
class QcRow:
    """One line of the QC table; `ok` is None when the report gives no verdict for it."""

    name: str
    value: str
    ok: bool | None

    def __post_init__(self) -> None:
        require_text(self.name, "name")
        require_text(self.value, "value")
        if self.ok is not None and not isinstance(self.ok, bool):
            raise ValueError(f"ok must be true, false or None, got {quoted(self.ok)}")

    def as_dict(self) -> dict[str, object]:
        return {"name": self.name, "value": self.value, "ok": self.ok}


@dataclass(frozen=True)
class Render:
    """The render the page plays, with the numbers measured on it."""

    file: str
    qc: tuple[QcRow, ...]

    def __post_init__(self) -> None:
        require_text(self.file, "file")

    def as_dict(self) -> dict[str, object]:
        return {"file": self.file, "qc": [row.as_dict() for row in self.qc]}


@dataclass(frozen=True)
class RenderDraft:
    """The render of a section, absent when its file is not on disk, with the needs it raised."""

    render: Render | None
    needs: tuple[Need, ...] = ()
