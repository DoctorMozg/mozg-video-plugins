"""The conform plan: what dvr-conform will build in Resolve, as values and as strict JSON.

JSON, conform_plan_version 2 (version 1, which has no inserts, is read too). Frames are plan
frames at project.timeline_fps, counted from the start of the timeline (apply adds the timeline's
own start frame); a source range ends exclusive.

  conform_plan_version  2
  created_at            UTC, 2026-10-19T09:30:00Z
  manifest              {path, sha256, manifest_id} of the manifest the plan was made from
  prepared              {path, sha256} of the prepare report, or null
  project               {name or null, timeline_fps, width, height, audio_rate, fit fill|fit|crop,
                          take_sound by_content|all|none, look, intro, outro, graded} a plan written
                          before fit reads it as null and sets no scaling, one before take_sound
                          mutes no take. look {path, sha256}, intro and outro are written only
                          for an episode of a series: the series LUT, and the shot ids of the
                          first and the last segment, which play the series' intro and outro.
                          graded [shot id, ...] is written only when some shot's footage carries
                          its grade already: the series LUT is not set on those
  settings              [[key, value], ...] timeline settings, in the order Resolve needs them
  media                 [{key shot:<id> or stem:<id>, path, sha256, bytes, kind video|audio,
                          frames, fps "24/1", width, height, has_audio, audio_codec,
                          audio_rate, audio_channels}] every file the plan uses, as it was
                          when planned; a plan written before audio_channels reads it as null
  segments              [{kind shot|gap, shot_id, scene_id, media_key, start_frame, frames,
                          source_in, source_out, reason, wanted_fallback, muted, audio_unstated,
                          dissolve_in, key}] the shots that are not inserts, in time order; they
                          make the timeline. A muted shot's own sound is placed switched off;
                          muted is null in a gap. audio_unstated: a take's sound kept because its
                          shot does not say. dissolve_in: frames of a dissolve from the shot
                          before, centred on the cut over frames both takes hold past their
                          windows. key: opening|turn|ending as the manifest marks the shot, else
                          null, and null in a plan written before it
  inserts               [{shot_id, scene_id, media_key, track, start_frame, frames, source_in,
                          source_out, sound under|add|own|duck, sound_track, key}] in time order. An
                          insert covers the pictures under it from V2 up, picture only; a later
                          insert is above every earlier one it overlaps. `sound_track` carries its
                          own sound (A1 for own, a lane of the insert kind for add and duck), null
                          for none; own and duck lower the stems for the insert's span
  logos, titles         written only when the manifest has logo cues or cues with a title template.
                          logos [{cue_id, file, sha256, width, height, track, start_frame, frames,
                          position, size, fade_in, fade_out}] a picture over the pictures from V2
                          up, size its share of the frame's width, the fades in frames. titles
                          [{cue_id, file, sha256, text, fields, track, start_frame, frames}] a
                          Fusion template whose first slot takes text and the others fields;
                          both go on tracks above every insert and share none
  skipped               [{shot_id, scene_id, reason, insert}] shots that got no place: a shot left
                          out of the segments (later shots move up) or an insert left out
  audio_tracks          [{index, kind, lane}] from A2 up, the stems first and then the lanes of
                          kind insert; A1 carries the sound of the pictures, which an own insert
                          replaces over its frames
  stems                 [{stem_id, kind, media_key, track, start_frame, source_in, source_out,
                          gain_db, duck_priority, ducked}] apply sets the gain on the item and
                          reads it back. ducked is true when the file is the bed dvr-prepare baked
                          with the stem's dips, false when the dips are carried, not applied. A
                          lip_sync voice stem of a speech_lipsync shot has none, its clip has it.
                          A bed of scenes has one entry per run of them, each reading its file on
                          from where the one before stopped
  captions              [{cue_id, start_frame, end_frame, text}] by start
  markers               [{frame, color Red|Yellow|Blue, name, note, duration}] one per frame
  findings              [{level warn|fail, code, path, message}] path is a JSON Pointer
  blocked               true when any finding fails; apply refuses a blocked plan
  totals                {frames, seconds, placed, gaps, skipped, inserts, inserts_skipped}

settings, blocked and totals follow from the other keys, and a file that disagrees with itself is
refused. Frames and seconds count the segments only: an insert adds no time. The manifest fields
generation, attempt and continuity_from are left unused; the project's disclosure and
loudness_target are for the render and verify steps.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypeVar

from dvrkit.cli_io import json_text
from dvrkit.conform_describe import describe_plan
from dvrkit.conform_values import (
    INPUT_SCALING,
    AudioTrack,
    Caption,
    InsertPlacement,
    LogoPlacement,
    ManifestRef,
    Marker,
    MediaFile,
    PlannedLook,
    PreparedRef,
    ProjectInfo,
    Segment,
    Skipped,
    StemPlacement,
    TitlePlacement,
    Totals,
)
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from dvrkit.report import clipped, quoted
from dvrkit.stamps import UTC_FORMAT
from dvrkit.strict_json import loads_strict

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

LOG = logging.getLogger(__name__)

PLAN_VERSION = 2
# Version 1 had no inserts; a plan of it is the same plan with none, so it is still read.
READ_VERSIONS = (1, 2)
SCALING_SETTING = "timelineInputResMismatchBehavior"

_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_KEYS = (
    "conform_plan_version",
    "created_at",
    "manifest",
    "prepared",
    "project",
    "settings",
    "media",
    "segments",
    "inserts",
    "skipped",
    "audio_tracks",
    "stems",
    "captions",
    "markers",
    "findings",
    "blocked",
    "totals",
)
# Written only when the manifest asks for graphics, so every other plan keeps its bytes.
GRAPHIC_KEYS = ("logos", "titles")
# What a plan of version 1 lacks: the inserts, and the fields the inserts added to other objects.
_V1_KEYS = tuple(key for key in _KEYS if key != "inserts")
_V1_OPTIONAL = {"skipped": ("insert",), "totals": ("inserts", "inserts_skipped")}
# Written only for an episode of a series, so the plan of any other piece keeps its bytes.
SERIES_KEYS = ("look", "intro", "outro")
# Added to version 2 later; a plan without them is read with the value unknown.
_LATER_OPTIONAL = {
    "media": ("audio_channels",),
    "project": ("fit", "take_sound", *SERIES_KEYS, "graded"),
    "segments": ("muted", "audio_unstated", "dissolve_in", "key"),
    "inserts": ("key",),
    "stems": ("ducked",),
}

V = TypeVar("V")
D = TypeVar("D", bound="DataclassInstance")


class PlanFormatError(ResolveError):
    """A plan file is not a conform plan this version reads; the message names the place."""


class PlanVersionError(PlanFormatError):
    """The plan file was written in another version of the format."""


def _members(items: object, kind: type[V], name: str) -> tuple[V, ...]:
    """The items as a tuple, each one of the class `kind`."""
    if isinstance(items, str | bytes) or not isinstance(items, Iterable):
        raise ValueError(f"{name} must be a list of {kind.__name__}, got {quoted(items)}")
    listed = tuple(items)
    for number, item in enumerate(listed):
        if not isinstance(item, kind):
            raise ValueError(f"{name}[{number}] must be a {kind.__name__}, got {quoted(item)}")
    return listed


def _unique(values: Iterable[object], what: str) -> None:
    seen: set[object] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"{what} {value!r} appears twice")
        seen.add(value)


def _check_within(what: str, end: int, length: int) -> None:
    if end > length:
        raise ValueError(f"{what} ends at frame {end}, after the pictures at frame {length}")


def _check_source(what: str, media_key: str, source_out: int, media: dict[str, MediaFile]) -> None:
    """A placed shot or insert has to read inside the file the plan lists for it."""
    item = media.get(media_key)
    if item is None:
        raise ValueError(f"{what} names {media_key!r}, which media does not list")
    if item.frames is None or source_out > item.frames:
        raise ValueError(
            f"{what} reads up to frame {source_out} of {item.key!r}, which has {item.frames} frames"
        )


def _check_dissolve(before: Segment | None, segment: Segment, media: dict[str, MediaFile]) -> None:
    """A dissolve joins two takes at a cut and plays frames each holds past its window: the half
    before the cut from the next take's head, the rest from the last take's tail."""
    frames = segment.dissolve_in
    if frames is None:
        return
    what = f"the dissolve into shot {segment.shot_id!r}"
    if before is None or before.end_frame != segment.start_frame:
        raise ValueError(f"{what} has no take ending at its cut")
    if segment.source_in is None or before.source_out is None or before.media_key is None:
        raise ValueError(f"{what} joins a gap, which has no frames to dissolve over")
    head, tail = frames // 2, frames - frames // 2
    held = media[before.media_key].frames or 0
    if segment.source_in < head or held - before.source_out < tail:
        raise ValueError(
            f"{what} needs {head} frames before the window of its take and {tail} after the "
            f"window of the take before; they hold {segment.source_in} and "
            f"{held - before.source_out}"
        )
    if head > before.frames or tail > segment.frames:
        raise ValueError(f"{what} is longer than the shots it joins")


def _check_stem(
    stem: StemPlacement, tracks: dict[int, AudioTrack], media: set[str], length: int
) -> None:
    """A stem needs a listed track of its own kind, a listed file and room before the end."""
    track = tracks.get(stem.track)
    if track is None:
        raise ValueError(f"stem {stem.stem_id!r} is on track {stem.track}, which is not listed")
    if track.kind != stem.kind:
        raise ValueError(f"stem {stem.stem_id!r} is a {stem.kind} on a {track.kind} track")
    if stem.media_key not in media:
        raise ValueError(
            f"stem {stem.stem_id!r} names {stem.media_key!r}, which media does not list"
        )
    _check_within(f"stem {stem.stem_id!r}", stem.end_frame, length)


@dataclass(frozen=True, kw_only=True)
class ConformPlan:
    """The whole plan; every reference between its parts is checked when it is made or read."""

    created_at: str
    manifest: ManifestRef
    prepared: PreparedRef | None
    project: ProjectInfo
    media: tuple[MediaFile, ...] = ()
    segments: tuple[Segment, ...] = ()
    inserts: tuple[InsertPlacement, ...] = ()
    logos: tuple[LogoPlacement, ...] = ()
    titles: tuple[TitlePlacement, ...] = ()
    skipped: tuple[Skipped, ...] = ()
    audio_tracks: tuple[AudioTrack, ...] = ()
    stems: tuple[StemPlacement, ...] = ()
    captions: tuple[Caption, ...] = ()
    markers: tuple[Marker, ...] = ()
    findings: tuple[Finding, ...] = ()

    def __post_init__(self) -> None:
        self._check_header()
        for name, kind in (
            ("media", MediaFile),
            ("segments", Segment),
            ("inserts", InsertPlacement),
            ("logos", LogoPlacement),
            ("titles", TitlePlacement),
            ("skipped", Skipped),
            ("audio_tracks", AudioTrack),
            ("stems", StemPlacement),
            ("captions", Caption),
            ("markers", Marker),
            ("findings", Finding),
        ):
            object.__setattr__(self, name, _members(getattr(self, name), kind, name))
        _unique((item.key for item in self.media), "media key")
        self._check_pictures()
        self._check_series()
        self._check_inserts()
        self._check_graphics()
        self._check_stems()
        self._check_texts()

    def _check_header(self) -> None:
        stamp = self.created_at
        if not isinstance(stamp, str) or _STAMP.fullmatch(stamp) is None:
            raise ValueError(f"created_at must look like 2026-10-19T09:30:00Z, got {quoted(stamp)}")
        try:
            datetime.strptime(stamp, UTC_FORMAT)
        except ValueError:
            raise ValueError(f"created_at {stamp!r} is not a real date and time") from None
        for name, kind in (
            ("manifest", ManifestRef),
            ("prepared", PreparedRef | None),
            ("project", ProjectInfo),
        ):
            if not isinstance(getattr(self, name), kind):
                raise ValueError(f"{name} has the wrong type: {quoted(getattr(self, name))}")

    @property
    def settings(self) -> tuple[tuple[str, str], ...]:
        """Timeline settings as Resolve takes them: custom first, then the size, the rate and how
        a picture of another size is scaled."""
        fit = self.project.fit
        scaling = () if fit is None else ((SCALING_SETTING, INPUT_SCALING[fit]),)
        return (
            ("useCustomSettings", "1"),
            ("timelineResolutionWidth", str(self.project.width)),
            ("timelineResolutionHeight", str(self.project.height)),
            ("timelineFrameRate", str(self.project.timeline_fps)),
            *scaling,
        )

    @property
    def blockers(self) -> tuple[Finding, ...]:
        return tuple(finding for finding in self.findings if finding.level == "fail")

    @property
    def blocked(self) -> bool:
        return bool(self.blockers)

    @property
    def length(self) -> int:
        """Frames the pictures last; everything else on the timeline has to end within them."""
        return self.segments[-1].end_frame if self.segments else 0

    @property
    def graphics(self) -> tuple[LogoPlacement | TitlePlacement, ...]:
        return (*self.logos, *self.titles)

    @property
    def video_tracks(self) -> int:
        """How many video tracks the timeline needs: V1, the inserts and the graphics above."""
        return max((*(i.track for i in self.inserts), *(g.track for g in self.graphics)), default=1)

    @property
    def totals(self) -> Totals:
        placed = sum(1 for segment in self.segments if segment.kind == "shot")
        left_out = sum(1 for entry in self.skipped if entry.insert)
        return Totals(
            frames=self.length,
            seconds=round(self.length / self.project.timeline_fps, 3),
            placed=placed,
            gaps=len(self.segments) - placed,
            skipped=len(self.skipped) - left_out,
            inserts=len(self.inserts),
            inserts_skipped=left_out,
        )

    def _check_pictures(self) -> None:
        _unique((segment.shot_id for segment in self.segments), "shot")
        _unique((insert.shot_id for insert in self.inserts), "insert")
        _unique((entry.shot_id for entry in self.skipped), "skipped shot")
        placed = {segment.shot_id for segment in self.segments}
        for entry in self.skipped:
            if entry.shot_id in placed:
                raise ValueError(f"shot {entry.shot_id!r} has a segment and is also skipped")
        for insert in self.inserts:
            if insert.shot_id in placed:
                raise ValueError(f"shot {insert.shot_id!r} is both a segment and an insert")
            if any(entry.shot_id == insert.shot_id for entry in self.skipped):
                raise ValueError(f"insert {insert.shot_id!r} is placed and also skipped")
        media = {item.key: item for item in self.media}
        previous_end = 0
        for number, segment in enumerate(self.segments):
            if segment.start_frame < previous_end:
                raise ValueError(
                    f"segment {number} (shot {segment.shot_id!r}) starts at frame "
                    f"{segment.start_frame}, before the segment ahead of it ends at frame "
                    f"{previous_end}"
                )
            previous_end = segment.end_frame
            if segment.media_key is not None and segment.source_out is not None:
                _check_source(
                    f"shot {segment.shot_id!r}", segment.media_key, segment.source_out, media
                )
            _check_dissolve(self.segments[number - 1] if number else None, segment, media)

    def _check_series(self) -> None:
        """The series intro opens the pictures and the outro closes them."""
        for name, wanted, at in (
            ("intro", self.project.intro, 0),
            ("outro", self.project.outro, -1),
        ):
            if wanted is None:
                continue
            found = self.segments[at].shot_id if self.segments else None
            if found != wanted:
                place = "first" if at == 0 else "last"
                raise ValueError(
                    f"the {name} {wanted!r} must be the {place} segment, and that is {found!r}"
                )

    def _check_inserts(self) -> None:
        """An insert lies inside the pictures, reads its own file and shares no track."""
        media = {item.key: item for item in self.media}
        tracks = {track.index: track for track in self.audio_tracks}
        video_free: dict[int, int] = {}
        sound_free: dict[int, int] = {}
        previous_start = 0
        for insert in self.inserts:
            what = f"insert {insert.shot_id!r}"
            if insert.start_frame < previous_start:
                raise ValueError(f"{what} is out of order: inserts go by start")
            previous_start = insert.start_frame
            _check_within(what, insert.end_frame, self.length)
            _check_source(what, insert.media_key, insert.source_out, media)
            if insert.start_frame < video_free.get(insert.track, 0):
                raise ValueError(f"{what} overlaps another insert on V{insert.track}")
            video_free[insert.track] = insert.end_frame
            self._check_insert_sound(insert, media[insert.media_key], tracks, sound_free)

    def _check_graphics(self) -> None:
        """A graphic lies inside the pictures, above every insert, and shares no track with one
        that overlaps it."""
        _unique((item.cue_id for item in self.graphics), "graphic cue")
        top = max((insert.track for insert in self.inserts), default=1)
        free: dict[int, int] = {}
        for item in sorted(self.graphics, key=lambda g: (g.start_frame, g.cue_id)):
            what = f"graphic {item.cue_id!r}"
            if item.track <= top:
                raise ValueError(f"{what} is on V{item.track}, under or among the inserts")
            _check_within(what, item.end_frame, self.length)
            if item.start_frame < free.get(item.track, 0):
                raise ValueError(f"{what} overlaps another graphic on V{item.track}")
            free[item.track] = item.end_frame

    @staticmethod
    def _check_insert_sound(
        insert: InsertPlacement,
        file: MediaFile,
        tracks: dict[int, AudioTrack],
        sound_free: dict[int, int],
    ) -> None:
        """Sound is placed for a file that has some and an insert that is not under."""
        what = f"insert {insert.shot_id!r}"
        wanted = insert.sound != "under" and file.has_audio
        if wanted != (insert.sound_track is not None):
            raise ValueError(
                f"{what} is {insert.sound} and its file "
                f"{'has' if file.has_audio else 'lacks'} sound, so sound_track must be "
                f"{'set' if wanted else 'null'}, not {insert.sound_track!r}"
            )
        if not insert.on_lane or insert.sound_track is None:
            return
        track = tracks.get(insert.sound_track)
        if track is None or track.kind != "insert":
            raise ValueError(
                f"{what} puts its sound on A{insert.sound_track}, which is not a listed insert lane"
            )
        if insert.start_frame < sound_free.get(track.index, 0):
            raise ValueError(f"{what} overlaps another insert sound on A{track.index}")
        sound_free[track.index] = insert.end_frame

    def _check_stems(self) -> None:
        indexes = [track.index for track in self.audio_tracks]
        if indexes != sorted(set(indexes)):
            raise ValueError("audio_tracks must list each track once, the lowest first")
        _unique(((track.kind, track.lane) for track in self.audio_tracks), "track lane")
        _unique(((stem.stem_id, stem.start_frame) for stem in self.stems), "stem at frame")
        tracks = {track.index: track for track in self.audio_tracks}
        media = {item.key for item in self.media}
        busy_until: dict[int, int] = {}
        read_to: dict[str, int] = {}
        for stem in sorted(self.stems, key=lambda stem: (stem.start_frame, stem.stem_id)):
            _check_stem(stem, tracks, media, self.length)
            if stem.start_frame < busy_until.get(stem.track, 0):
                raise ValueError(
                    f"stem {stem.stem_id!r} overlaps another stem on track {stem.track}"
                )
            busy_until[stem.track] = stem.end_frame
            # A bed of scenes is listed once a run, each reading on where the one before stopped.
            if stem.stem_id in read_to and stem.source_in != read_to[stem.stem_id]:
                raise ValueError(
                    f"stem {stem.stem_id!r} at frame {stem.start_frame} reads its file from frame "
                    f"{stem.source_in}, not on from frame {read_to[stem.stem_id]}"
                )
            read_to[stem.stem_id] = stem.source_out

    def _check_texts(self) -> None:
        _unique((caption.cue_id for caption in self.captions), "caption")
        previous_start = 0
        for caption in self.captions:
            if caption.start_frame < previous_start:
                raise ValueError(
                    f"caption {caption.cue_id!r} is out of order: captions go by start"
                )
            _check_within(f"caption {caption.cue_id!r}", caption.end_frame, self.length)
            previous_start = caption.start_frame
        last: int | None = None
        for marker in self.markers:
            if last is not None and marker.frame < last:
                raise ValueError(
                    f"marker at frame {marker.frame} is out of order: markers go by frame"
                )
            if marker.frame == last:
                raise ValueError(f"two markers share frame {marker.frame}, and Resolve takes one")
            _check_within(f"marker at frame {marker.frame}", marker.end_frame, self.length)
            last = marker.frame

    def as_dict(self) -> dict[str, object]:
        """The plan as JSON-ready values, the keys in the order of the module docstring."""
        graphics = {
            "logos": [asdict(item) for item in self.logos],
            "titles": [asdict(item) for item in self.titles],
        }
        document = {
            "conform_plan_version": PLAN_VERSION,
            "created_at": self.created_at,
            "manifest": asdict(self.manifest),
            "prepared": None if self.prepared is None else asdict(self.prepared),
            "project": _project_dict(self.project),
            "settings": [list(pair) for pair in self.settings],
            "media": [asdict(item) for item in self.media],
            "segments": [asdict(item) for item in self.segments],
            "inserts": [asdict(item) for item in self.inserts],
            "skipped": [asdict(item) for item in self.skipped],
            "audio_tracks": [asdict(item) for item in self.audio_tracks],
            "stems": [asdict(item) for item in self.stems],
            "captions": [asdict(item) for item in self.captions],
            "markers": [asdict(item) for item in self.markers],
            "findings": [asdict(item) for item in self.findings],
            "blocked": self.blocked,
            "totals": asdict(self.totals),
        }
        # Written after the inserts, where the module text lists them, and only when there are some.
        ordered: dict[str, object] = {}
        for key, value in document.items():
            ordered[key] = value
            if key == "inserts":
                ordered.update({k: v for k, v in graphics.items() if v})
        return ordered

    def to_json(self) -> str:
        """The plan as JSON text, indented, with a closing newline."""
        return json_text(self.as_dict())

    @classmethod
    def from_json(cls, text: str) -> ConformPlan:
        """Reads plan text; anything that is not exactly a plan of this version is refused."""
        if not isinstance(text, str):
            raise ValueError(f"text must be a str, got {quoted(text)}")
        try:
            document = loads_strict(text)
        except ValueError as error:
            raise PlanFormatError(f"the plan is not valid JSON: {clipped(str(error))}") from error
        plan = _plan_of(document)
        LOG.info(
            "read a plan of %d segment(s), %d insert(s) and %d stem(s), blocked=%s",
            len(plan.segments),
            len(plan.inserts),
            len(plan.stems),
            plan.blocked,
        )
        return plan

    def describe(self) -> str:
        """The plan as a person reads it before approving it, the blockers first."""
        return describe_plan(self)


def _project_dict(project: ProjectInfo) -> dict[str, object]:
    found = asdict(project)
    # The graded shots are written only when there are some, so every other plan keeps its bytes.
    return {
        key: value
        for key, value in found.items()
        if (key not in SERIES_KEYS or value is not None) and (key != "graded" or value)
    }


def _read_project(data: object) -> ProjectInfo:
    members = _object(
        data, [item.name for item in fields(ProjectInfo)], "/project", _LATER_OPTIONAL["project"]
    )
    look = members.get("look")
    if look is not None:
        members = {**members, "look": _read(PlannedLook, look, "/project/look")}
    graded = members.get("graded")
    if graded is not None:
        if not isinstance(graded, list):
            raise PlanFormatError(f"/project/graded must be a JSON list, got {quoted(graded)}")
        members = {**members, "graded": tuple(graded)}
    try:
        return ProjectInfo(**members)
    except ValueError as error:
        raise PlanFormatError(f"/project: {error}") from error


def _names(keys: Sequence[str]) -> str:
    return clipped(", ".join(quoted(key) for key in keys))


def _object(
    value: object, keys: Sequence[str], where: str, optional: Sequence[str] = ()
) -> dict[str, Any]:
    """The members of a JSON object that holds exactly `keys`, `optional` ones apart."""
    place = where or "the plan"
    if not isinstance(value, dict):
        raise PlanFormatError(f"{place} must be a JSON object, got {quoted(value)}")
    missing = [key for key in keys if key not in value and key not in optional]
    if missing:
        raise PlanFormatError(f"{place} lacks {_names(missing)}")
    unknown = [key for key in value if key not in keys]
    if unknown:
        raise PlanFormatError(f"{place} has unknown {_names(unknown)}")
    return value


def _read(kind: type[D], data: object, where: str, optional: Sequence[str] = ()) -> D:
    """One value of the plan from its JSON object, which has to hold exactly its fields."""
    members = _object(data, [item.name for item in fields(kind)], where, optional)
    try:
        return kind(**members)
    except ValueError as error:
        raise PlanFormatError(f"{where}: {error}") from error


def _read_all(kind: type[D], root: dict[str, Any], key: str, version: int) -> tuple[D, ...]:
    items = root[key]
    if not isinstance(items, list):
        raise PlanFormatError(f"/{key} must be a list, got {quoted(items)}")
    optional = (*(_V1_OPTIONAL.get(key, ()) if version == 1 else ()), *_LATER_OPTIONAL.get(key, ()))
    return tuple(
        _read(kind, item, f"/{key}/{number}", optional) for number, item in enumerate(items)
    )


def _read_graphics(kind: type[D], root: dict[str, Any], key: str, version: int) -> tuple[D, ...]:
    """The graphics of a key a plan may lack; a key that is present has to list some."""
    if key not in root:
        return ()
    if not root[key]:
        raise PlanFormatError(f"/{key} is written only when it lists something, and it is empty")
    return _read_all(kind, root, key, version)


def _version_of(document: object) -> int:
    """The version is judged before the keys: a plan of another version may have other keys."""
    if not isinstance(document, dict) or "conform_plan_version" not in document:
        return PLAN_VERSION
    version = document["conform_plan_version"]
    if type(version) is not int:
        raise PlanFormatError(
            f"/conform_plan_version must be a whole number, one of {_versions()}, "
            f"got {quoted(version)}"
        )
    if version not in READ_VERSIONS:
        raise PlanVersionError(
            f"the plan is version {version}, this dvrkit reads versions {_versions()}"
        )
    return version


def _versions() -> str:
    return " and ".join(str(version) for version in READ_VERSIONS)


def _plan_of(document: object) -> ConformPlan:
    version = _version_of(document)
    keys = (*(_V1_KEYS if version == 1 else _KEYS), *GRAPHIC_KEYS)
    root = _object(document, keys, "", GRAPHIC_KEYS)
    prepared = root["prepared"]
    try:
        plan = ConformPlan(
            created_at=root["created_at"],
            manifest=_read(ManifestRef, root["manifest"], "/manifest"),
            prepared=None if prepared is None else _read(PreparedRef, prepared, "/prepared"),
            project=_read_project(root["project"]),
            media=_read_all(MediaFile, root, "media", version),
            segments=_read_all(Segment, root, "segments", version),
            inserts=_read_all(InsertPlacement, root, "inserts", version) if version > 1 else (),
            logos=_read_graphics(LogoPlacement, root, "logos", version),
            titles=_read_graphics(TitlePlacement, root, "titles", version),
            skipped=_read_all(Skipped, root, "skipped", version),
            audio_tracks=_read_all(AudioTrack, root, "audio_tracks", version),
            stems=_read_all(StemPlacement, root, "stems", version),
            captions=_read_all(Caption, root, "captions", version),
            markers=_read_all(Marker, root, "markers", version),
            findings=_read_all(Finding, root, "findings", version),
        )
    except ValueError as error:
        raise PlanFormatError(str(error)) from error
    _check_derived(plan, root, version)
    return plan


def _check_derived(plan: ConformPlan, root: dict[str, Any], version: int) -> None:
    """The keys that follow from the others have to say what the others say."""
    if root["settings"] != [list(pair) for pair in plan.settings]:
        raise PlanFormatError("/settings do not follow from /project, which sets them")
    if root["blocked"] is not plan.blocked:
        raise PlanFormatError(
            f"/blocked is {quoted(root['blocked'])} but the findings make it "
            f"{'true' if plan.blocked else 'false'}"
        )
    optional = _V1_OPTIONAL["totals"] if version == 1 else ()
    totals = _read(Totals, root["totals"], "/totals", optional)
    if totals != plan.totals:
        raise PlanFormatError(
            f"/totals say {asdict(totals)} but the segments add up to {asdict(plan.totals)}"
        )
