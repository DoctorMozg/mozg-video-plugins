"""The values a conform plan is made of; each checks itself when made, so no plan is malformed."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal, TypeVar, get_args

from dvrkit.graphics import LOGO_POSITIONS, LogoPosition
from dvrkit.report import quoted
from dvrkit.validate import (
    is_whole,
    require_non_negative,
    require_number,
    require_text,
    require_whole,
)

SegmentKind = Literal["shot", "gap"]
Fallback = Literal["black", "hold", "title"]
StemKind = Literal["voice", "music", "sfx", "ambience"]
MediaKind = Literal["video", "audio"]
MarkerColor = Literal["Red", "Yellow", "Blue"]
InsertSound = Literal["under", "add", "own", "duck"]
Fit = Literal["fill", "fit", "crop"]
TakeSound = Literal["by_content", "all", "none"]
ShotKey = Literal["opening", "turn", "ending"]
# The lanes of the sound that `add` inserts bring come after the lanes of the stems.
TrackKind = Literal["voice", "music", "sfx", "ambience", "insert"]

SEGMENT_KINDS: tuple[SegmentKind, ...] = get_args(SegmentKind)
FALLBACKS: tuple[Fallback, ...] = get_args(Fallback)
# The order of the kinds is the order of their tracks, voice first.
STEM_KINDS: tuple[StemKind, ...] = get_args(StemKind)
MEDIA_KINDS: tuple[MediaKind, ...] = get_args(MediaKind)
# The order is the strength: markers that share a frame become one in the first colour.
MARKER_COLORS: tuple[MarkerColor, ...] = get_args(MarkerColor)
INSERT_SOUNDS: tuple[InsertSound, ...] = get_args(InsertSound)
# `add` and `duck` play the insert's sound on a lane beside the sound under it.
LANE_SOUNDS: tuple[InsertSound, ...] = ("add", "duck")
# The stems under an `own` or `duck` insert are lowered for its span.
DUCKING_SOUNDS: tuple[InsertSound, ...] = ("own", "duck")
FITS: tuple[Fit, ...] = get_args(Fit)
TAKE_SOUNDS: tuple[TakeSound, ...] = get_args(TakeSound)
SHOT_KEYS: tuple[ShotKey, ...] = get_args(ShotKey)
# Resolve's names for scaling a picture of another size, as the stub lists them; that each one
# scales as its manual entry says on a timeline of custom settings is UNTESTED live.
INPUT_SCALING: dict[Fit, str] = {"fill": "scaleToCrop", "fit": "scaleToFit", "crop": "centerCrop"}
TRACK_KINDS: tuple[TrackKind, ...] = get_args(TrackKind)
# Why a shot has no picture. The planner emits nothing outside this tuple.
GAP_REASONS = (
    "status_planned",
    "status_missing",
    "status_refused",
    "status_stale",
    "no_file",
    "not_in_report",
    "prepare_failed",
    "source_changed",
    "hash_changed",
    "file_unreadable",
    "image_not_supported",
    "source_range_invalid",
    "no_video",
    "no_frames",
    "frames_off_plan",
    "audio_missing",
)
# Why an insert got no place; it is left out and the shots under it show.
INSERT_REASONS = ("anchor_skipped", "insert_past_end")
# Graphics go on the video tracks above the inserts, so the first one is chosen by the planner.
GRAPHIC_REASONS = ("graphic_file_unusable", "graphic_span_empty")
# A1 carries the sound of the pictures, so the stems start on A2.
FIRST_STEM_TRACK = 2
# V1 carries the shots, so the inserts start on V2.
FIRST_INSERT_TRACK = 2
# The series intro and outro are segments of V1 under these ids, in a scene of their own.
SERIES_SCENE = "series"
SERIES_INTRO = "series.intro"
SERIES_OUTRO = "series.outro"

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_HASH = re.compile(r"[0-9a-f]{64}")
_RATE = re.compile(r"[1-9][0-9]*/[1-9][0-9]*")
_MEDIA_KEY = re.compile(r"(shot|stem):[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")

S = TypeVar("S", bound=str)


def _identifier(value: object, name: str) -> str:
    """An id as the manifest writes them, which is also how the plan keys its entries."""
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise ValueError(
            f"{name} must be an id of letters, digits, '_', '.' or '-' (at most 128), "
            f"got {quoted(value)}"
        )
    return value


def _digest(value: object, name: str) -> str:
    if not isinstance(value, str) or _HASH.fullmatch(value) is None:
        raise ValueError(f"{name} must be 64 lowercase hex digits, got {quoted(value)}")
    return value


def _absolute_path(value: object, name: str) -> str:
    if not isinstance(value, str) or not value or not PurePath(value).is_absolute():
        raise ValueError(f"{name} must be an absolute path, got {quoted(value)}")
    return value


def _member(value: object, allowed: tuple[S, ...], name: str) -> S:
    for option in allowed:
        if value == option:
            return option
    raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {quoted(value)}")


def _flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false, got {quoted(value)}")
    return value


def _optional(value: object, check: Callable[[object, str], object], name: str) -> None:
    """Runs `check(value, name)` unless the value is None."""
    if value is not None:
        check(value, name)


def _media_key_kind(key: object, name: str = "media_key") -> str:
    """`shot` or `stem`: the part of a key such as `shot:s01` before the colon."""
    found = _MEDIA_KEY.fullmatch(key) if isinstance(key, str) else None
    if found is None:
        raise ValueError(f"{name} must look like shot:<id> or stem:<id>, got {quoted(key)}")
    return found.group(1)


def _count(value: object, name: str) -> int:
    return require_whole(value, name, least=1)


def _frame(value: object, name: str) -> int:
    return require_whole(value, name)


def _dissolve(value: object, name: str) -> int:
    # Resolve centres a dissolve on the cut, so it needs a frame on each side of it.
    return require_whole(value, name, least=2)


def _shot_key(value: object, name: str) -> ShotKey:
    return _member(value, SHOT_KEYS, name)


@dataclass(frozen=True)
class ManifestRef:
    """The manifest file a plan was made from, as it was when read."""

    path: str
    sha256: str
    manifest_id: str

    def __post_init__(self) -> None:
        _absolute_path(self.path, "path")
        _digest(self.sha256, "sha256")
        _identifier(self.manifest_id, "manifest_id")


@dataclass(frozen=True)
class PreparedRef:
    """The prepare report a plan took its files from, as it was when read."""

    path: str
    sha256: str

    def __post_init__(self) -> None:
        _absolute_path(self.path, "path")
        _digest(self.sha256, "sha256")


@dataclass(frozen=True)
class PlannedLook:
    """The series LUT the build puts on the pictures of the episode, as it was when planned."""

    path: str
    sha256: str

    def __post_init__(self) -> None:
        _absolute_path(self.path, "path")
        _digest(self.sha256, "sha256")


@dataclass(frozen=True)
class ProjectInfo:
    """The project settings the timeline is built with; the rate counts whole frames.
    `fit` and `take_sound` are None only in a plan written before them: Resolve scales and every
    take plays. `look`, `intro` and `outro` are set for an episode of a series: the LUT, and the
    shot ids of the first and the last segment, which play the series' own clips. `graded` names
    the shots whose footage carries its own grade, which the series LUT leaves alone."""

    name: str | None
    timeline_fps: int
    width: int
    height: int
    audio_rate: int
    fit: Fit | None = None
    take_sound: TakeSound | None = None
    look: PlannedLook | None = None
    intro: str | None = None
    outro: str | None = None
    graded: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _optional(self.name, require_text, "name")
        for name in ("timeline_fps", "width", "height", "audio_rate"):
            _count(getattr(self, name), name)
        _optional(self.fit, lambda value, name: _member(value, FITS, name), "fit")
        _optional(
            self.take_sound, lambda value, name: _member(value, TAKE_SOUNDS, name), "take_sound"
        )
        if self.look is not None and not isinstance(self.look, PlannedLook):
            raise ValueError(f"look must be a PlannedLook or None, got {quoted(self.look)}")
        _optional(self.intro, _identifier, "intro")
        _optional(self.outro, _identifier, "outro")
        if not isinstance(self.graded, tuple):
            raise ValueError(f"graded must be a tuple of shot ids, got {quoted(self.graded)}")
        for shot_id in self.graded:
            _identifier(shot_id, "graded")
        if self.intro is not None and self.intro == self.outro:
            raise ValueError(f"the intro and the outro cannot be one shot, got {self.intro!r}")


@dataclass(frozen=True, kw_only=True)
class MediaFile:
    """A file the plan uses, as it was when planned: apply refuses it if it changed since."""

    key: str
    path: str
    sha256: str
    bytes: int
    kind: MediaKind
    frames: int | None = None
    fps: str | None = None
    width: int | None = None
    height: int | None = None
    has_audio: bool = False
    audio_codec: str | None = None
    audio_rate: int | None = None
    # The channels of the sound decide the subtype of the audio track it is placed on.
    audio_channels: int | None = None

    def __post_init__(self) -> None:
        owner = _media_key_kind(self.key, "key")
        _absolute_path(self.path, "path")
        _digest(self.sha256, "sha256")
        _count(self.bytes, "bytes")
        _member(self.kind, MEDIA_KINDS, "kind")
        _flag(self.has_audio, "has_audio")
        for name in ("frames", "width", "height", "audio_rate", "audio_channels"):
            _optional(getattr(self, name), _count, name)
        _optional(self.audio_codec, require_text, "audio_codec")
        if self.fps is not None and (
            not isinstance(self.fps, str) or not _RATE.fullmatch(self.fps)
        ):
            raise ValueError(f"fps must look like 24/1, got {quoted(self.fps)}")
        self._check_kind(owner)

    def _check_kind(self, owner: str) -> None:
        if owner == "shot" and self.kind != "video":
            raise ValueError(
                f"{self.key!r} is a shot, so its file must be a video, not a {self.kind}"
            )
        if owner == "stem" and self.kind != "audio":
            raise ValueError(
                f"{self.key!r} is a stem, so its file must be a sound, not a {self.kind}"
            )
        if self.kind == "video" and self.frames is None:
            raise ValueError(f"video file {self.key!r} must state its frames")
        if self.kind == "audio" and not self.has_audio:
            raise ValueError(f"sound file {self.key!r} must have sound")
        if self.kind == "audio" and (self.frames, self.fps, self.width, self.height) != (None,) * 4:
            raise ValueError(f"sound file {self.key!r} cannot state frames, an fps or a size")


@dataclass(frozen=True, kw_only=True)
class Segment:
    """A stretch of the timeline: a placed shot, or a gap where a shot is missing. `muted` says a
    shot's own sound is placed switched off; None in a gap and in a plan written before it.
    `audio_unstated` marks a take whose sound is kept only because its shot does not say.
    `dissolve_in` is the length of a dissolve from the shot before, centred on the cut. `key` is
    the key shot the manifest marks; None for any other and in a plan written before it."""

    kind: SegmentKind
    shot_id: str
    scene_id: str
    media_key: str | None = None
    start_frame: int
    frames: int
    source_in: int | None = None
    source_out: int | None = None
    reason: str | None = None
    wanted_fallback: Fallback | None = None
    muted: bool | None = None
    audio_unstated: bool = False
    dissolve_in: int | None = None
    key: ShotKey | None = None

    def __post_init__(self) -> None:
        _member(self.kind, SEGMENT_KINDS, "kind")
        _identifier(self.shot_id, "shot_id")
        _identifier(self.scene_id, "scene_id")
        _frame(self.start_frame, "start_frame")
        _count(self.frames, "frames")
        _optional(self.muted, _flag, "muted")
        _flag(self.audio_unstated, "audio_unstated")
        _optional(self.dissolve_in, _dissolve, "dissolve_in")
        _optional(self.key, _shot_key, "key")
        if self.kind == "shot":
            self._check_shot()
        else:
            self._check_gap()

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames

    def _check_shot(self) -> None:
        if self.media_key is None or self.source_in is None or self.source_out is None:
            raise ValueError(
                f"shot segment {self.shot_id!r} needs media_key, source_in and source_out"
            )
        if _media_key_kind(self.media_key) != "shot":
            raise ValueError(
                f"shot segment {self.shot_id!r} names {self.media_key!r}, not a shot file"
            )
        _frame(self.source_in, "source_in")
        _count(self.source_out, "source_out")
        if self.source_out <= self.source_in:
            raise ValueError(
                f"shot segment {self.shot_id!r} reads frames {self.source_in} to "
                f"{self.source_out}, which is no range"
            )
        if self.frames != self.source_out - self.source_in:
            raise ValueError(
                f"shot segment {self.shot_id!r} lasts {self.frames} frames but reads "
                f"{self.source_out - self.source_in}: a plan does not retime"
            )
        if self.reason is not None or self.wanted_fallback is not None:
            raise ValueError(f"shot segment {self.shot_id!r} cannot carry a gap reason or fallback")
        if self.audio_unstated and self.muted:
            raise ValueError(
                f"shot segment {self.shot_id!r} cannot keep its sound for an unstated audio "
                "content and mute it"
            )

    def _check_gap(self) -> None:
        if (self.media_key, self.source_in, self.source_out) != (None, None, None):
            raise ValueError(f"gap segment {self.shot_id!r} cannot name a file or a source range")
        if self.muted is not None or self.audio_unstated:
            raise ValueError(f"gap segment {self.shot_id!r} has no sound to mute or keep")
        if self.dissolve_in is not None:
            raise ValueError(f"gap segment {self.shot_id!r} has no picture to dissolve into")
        _member(self.reason, GAP_REASONS, "reason")
        _member(self.wanted_fallback, FALLBACKS, "wanted_fallback")


@dataclass(frozen=True, kw_only=True)
class InsertPlacement:
    """A shot laid over the pictures: picture only on a video track above V1.

    `sound` says what it does to the sound under it, and `sound_track` is the audio track that
    carries its own sound: A1 for `own`, a lane of the `insert` kind for `add` and `duck`, None
    when it places none (`under`, or a file without sound). `key` is as on a segment.
    """

    shot_id: str
    scene_id: str
    media_key: str
    track: int
    start_frame: int
    frames: int
    source_in: int
    source_out: int
    sound: InsertSound = "under"
    sound_track: int | None = None
    key: ShotKey | None = None

    def __post_init__(self) -> None:
        _identifier(self.shot_id, "shot_id")
        _identifier(self.scene_id, "scene_id")
        if _media_key_kind(self.media_key) != "shot":
            raise ValueError(f"insert {self.shot_id!r} names {self.media_key!r}, not a shot file")
        if not is_whole(self.track) or self.track < FIRST_INSERT_TRACK:
            raise ValueError(
                f"track must be {FIRST_INSERT_TRACK} or more, got {quoted(self.track)}: "
                "V1 carries the shots"
            )
        _frame(self.start_frame, "start_frame")
        _count(self.frames, "frames")
        _frame(self.source_in, "source_in")
        _count(self.source_out, "source_out")
        if self.frames != self.source_out - self.source_in:
            raise ValueError(
                f"insert {self.shot_id!r} lasts {self.frames} frames but reads "
                f"{self.source_out - self.source_in}: a plan does not retime"
            )
        _member(self.sound, INSERT_SOUNDS, "sound")
        _optional(self.key, _shot_key, "key")
        self._check_sound_track()

    def _check_sound_track(self) -> None:
        track = self.sound_track
        if track is None:
            return
        if self.sound == "under":
            raise ValueError(f"insert {self.shot_id!r} is under, so it places no sound")
        if self.sound == "own" and track != 1:
            raise ValueError(f"insert {self.shot_id!r} is own, so its sound goes on A1")
        if self.on_lane and (not is_whole(track) or track < FIRST_STEM_TRACK):
            raise ValueError(
                f"insert {self.shot_id!r} is {self.sound}, so its sound goes on "
                f"A{FIRST_STEM_TRACK} or above, not on {quoted(track)}"
            )

    @property
    def on_lane(self) -> bool:
        return self.sound in LANE_SOUNDS

    @property
    def ducks_stems(self) -> bool:
        return self.sound in DUCKING_SOUNDS

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True)
class Skipped:
    """A shot that got no place. A main-line shot left out lets the later shots move up; an
    insert left out (`insert` true) lets the shots under it show."""

    shot_id: str
    scene_id: str
    reason: str
    insert: bool = False

    def __post_init__(self) -> None:
        _identifier(self.shot_id, "shot_id")
        _identifier(self.scene_id, "scene_id")
        _flag(self.insert, "insert")
        _member(
            self.reason, (*GAP_REASONS, *INSERT_REASONS) if self.insert else GAP_REASONS, "reason"
        )


@dataclass(frozen=True)
class AudioTrack:
    """An audio track above A1; `lane` counts the tracks of one kind from 0."""

    index: int
    kind: TrackKind
    lane: int

    def __post_init__(self) -> None:
        if not is_whole(self.index) or self.index < FIRST_STEM_TRACK:
            raise ValueError(
                f"index must be {FIRST_STEM_TRACK} or more, got {quoted(self.index)}: "
                "A1 carries the sound of the pictures"
            )
        _member(self.kind, TRACK_KINDS, "kind")
        _frame(self.lane, "lane")


@dataclass(frozen=True, kw_only=True)
class StemPlacement:
    """A sound file on an audio track; `ducked` when the file is the bed dvr-prepare baked with
    the stem's dips, else the dips are carried and not applied."""

    stem_id: str
    kind: StemKind
    media_key: str
    track: int
    start_frame: int
    source_in: int
    source_out: int
    gain_db: float | None = None
    duck_priority: int | None = None
    ducked: bool = False

    def __post_init__(self) -> None:
        _identifier(self.stem_id, "stem_id")
        _member(self.kind, STEM_KINDS, "kind")
        if _media_key_kind(self.media_key) != "stem":
            raise ValueError(f"stem {self.stem_id!r} names {self.media_key!r}, not a stem file")
        if not is_whole(self.track) or self.track < FIRST_STEM_TRACK:
            raise ValueError(f"track must be {FIRST_STEM_TRACK} or more, got {quoted(self.track)}")
        _frame(self.start_frame, "start_frame")
        _frame(self.source_in, "source_in")
        _count(self.source_out, "source_out")
        if self.source_out <= self.source_in:
            raise ValueError(
                f"stem {self.stem_id!r} reads frames {self.source_in} to {self.source_out}, "
                "which is no range"
            )
        if self.gain_db is not None:
            object.__setattr__(self, "gain_db", require_number(self.gain_db, "gain_db"))
        _optional(self.duck_priority, _frame, "duck_priority")
        if not isinstance(self.ducked, bool):
            raise ValueError(f"ducked must be true or false, got {quoted(self.ducked)}")
        if self.ducked and self.duck_priority is None:
            raise ValueError(f"stem {self.stem_id!r} is ducked but has no duck_priority")

    @property
    def frames(self) -> int:
        return self.source_out - self.source_in

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True)
class Caption:
    """A caption shown from `start_frame` up to but not including `end_frame`."""

    cue_id: str
    start_frame: int
    end_frame: int
    text: str

    def __post_init__(self) -> None:
        _identifier(self.cue_id, "cue_id")
        _frame(self.start_frame, "start_frame")
        _frame(self.end_frame, "end_frame")
        if self.end_frame <= self.start_frame:
            raise ValueError(
                f"caption {self.cue_id!r} ends at frame {self.end_frame}, not after its start "
                f"at frame {self.start_frame}"
            )
        require_text(self.text, "text")


@dataclass(frozen=True)
class Marker:
    """A timeline marker; Resolve takes one per frame, a known colour and a length of a frame."""

    frame: int
    color: MarkerColor
    name: str
    note: str
    duration: int

    def __post_init__(self) -> None:
        _frame(self.frame, "frame")
        _member(self.color, MARKER_COLORS, "color")
        require_text(self.name, "name")
        if not isinstance(self.note, str):
            raise ValueError(f"note must be a text, got {quoted(self.note)}")
        _count(self.duration, "duration")

    @property
    def end_frame(self) -> int:
        return self.frame + self.duration


def _fade(value: object, name: str) -> int:
    """A fade is no fade (0) or a dissolve of 2 frames or more, which needs a frame each side."""
    fade = require_whole(value, name)
    if fade == 1:
        raise ValueError(f"{name} must be 0 or at least 2 frames, got 1")
    return fade


def _graphic_track(value: object) -> int:
    if not is_whole(value) or value < FIRST_INSERT_TRACK:
        raise ValueError(
            f"track must be {FIRST_INSERT_TRACK} or more, got {quoted(value)}: V1 carries the shots"
        )
    return int(value)


@dataclass(frozen=True, kw_only=True)
class LogoPlacement:
    """A logo picture laid over the pictures on a video track above V1: `size` of the frame's
    width wide at `position`, faded in and out over `fade_in` and `fade_out` frames."""

    cue_id: str
    file: str
    sha256: str
    width: int
    height: int
    track: int
    start_frame: int
    frames: int
    position: LogoPosition
    size: float
    fade_in: int = 0
    fade_out: int = 0

    def __post_init__(self) -> None:
        _identifier(self.cue_id, "cue_id")
        _absolute_path(self.file, "file")
        _digest(self.sha256, "sha256")
        _count(self.width, "width")
        _count(self.height, "height")
        _graphic_track(self.track)
        _frame(self.start_frame, "start_frame")
        _count(self.frames, "frames")
        _member(self.position, LOGO_POSITIONS, "position")
        if not isinstance(self.size, int | float) or isinstance(self.size, bool):
            raise ValueError(f"size must be a number, got {quoted(self.size)}")
        if not 0 < self.size <= 1:
            raise ValueError(f"size must be above 0 and at most 1, got {self.size!r}")
        _fade(self.fade_in, "fade_in")
        _fade(self.fade_out, "fade_out")
        if self.fade_in + self.fade_out > self.frames:
            raise ValueError(
                f"logo {self.cue_id!r} fades over {self.fade_in + self.fade_out} frames "
                f"but shows for {self.frames}"
            )

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True, kw_only=True)
class TitlePlacement:
    """A Fusion title template laid over the pictures on a video track above V1; `text` fills the
    first slot of the template and `fields` the others by their label."""

    cue_id: str
    file: str
    sha256: str
    text: str
    fields: dict[str, str]
    track: int
    start_frame: int
    frames: int

    def __post_init__(self) -> None:
        _identifier(self.cue_id, "cue_id")
        _absolute_path(self.file, "file")
        _digest(self.sha256, "sha256")
        require_text(self.text, "text")
        if not isinstance(self.fields, dict) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in self.fields.items()
        ):
            raise ValueError(f"fields must map slot names to texts, got {quoted(self.fields)}")
        _graphic_track(self.track)
        _frame(self.start_frame, "start_frame")
        _count(self.frames, "frames")

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


@dataclass(frozen=True)
class Totals:
    """What the plan adds up to; all of it follows from the segments and the inserts. Frames and
    seconds are those of the shots, which the inserts do not lengthen."""

    frames: int
    seconds: float
    placed: int
    gaps: int
    skipped: int
    inserts: int = 0
    inserts_skipped: int = 0

    def __post_init__(self) -> None:
        for name in ("frames", "placed", "gaps", "skipped", "inserts", "inserts_skipped"):
            _frame(getattr(self, name), name)
        object.__setattr__(self, "seconds", require_non_negative(self.seconds, "seconds"))
