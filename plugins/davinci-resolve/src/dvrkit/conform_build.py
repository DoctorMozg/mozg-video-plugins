"""Builds the timeline of a conform plan in the open project; every answer of Resolve is checked.

The first answer that is not what the plan needs raises BuildError. Nothing is deleted or retried:
a failed run is parked and reported by the caller, and the person plans again under a new run name.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, TypeVar, cast

from dvrkit.audio_items import check_subtype, set_volume, switch_off
from dvrkit.conform_audio import track_sounds
from dvrkit.conform_audit import PlacedShot, placed_shots, require_plan
from dvrkit.conform_graphics_build import GraphicsBuilder
from dvrkit.conform_model import SCALING_SETTING, ConformPlan
from dvrkit.conform_report import write_new_file
from dvrkit.conform_run import shown_path
from dvrkit.conform_sound import SoundPiece, picture_sound
from dvrkit.conform_values import InsertPlacement, MediaFile, StemPlacement
from dvrkit.errors import ResolveError, require
from dvrkit.lut_library import LutLibrary, safe_stem
from dvrkit.manifest_checks import Finding
from dvrkit.report import quoted
from dvrkit.session import ResolveSession
from dvrkit.srt import SrtCue, cues_to_srt
from dvrkit.stage import RunStage, same_setting
from dvrkit.track_items import clips_on, placed_items, whole

if TYPE_CHECKING:
    from DaVinciResolveScript import (
        AppendClipInfo,
        ImportClipInfo,
        MediaPool,
        MediaPoolItem,
        Timeline,
        TimelineItem,
        TransitionOptions,
    )

LOG = logging.getLogger(__name__)

TIMELINE_ROLE = "conform"
# The sweep appended nine clips at most in one call; fifty keeps a short answer easy to place.
PICTURE_CHUNK = 50
PICTURE_ONLY = 1
AUDIO_ONLY = 2
MAX_AUDIO_TRACKS = 32
MAX_VIDEO_TRACKS = 32
VIDEO_TYPES = ("Video + Audio", "Video")
RATE_TOLERANCE = 0.01
FORMAT_KEYS = ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate")
# Read back after they are set; the scaling is absent from a plan written before the fit.
READ_BACK_KEYS = (*FORMAT_KEYS, SCALING_SETTING)

TRACK_WORDS = {"audio": "an audio track", "video": "a video track"}
# Measured in the sandbox (timeline-transitions): on the outgoing item, centred on the cut.
DISSOLVE: TransitionOptions = {
    "type": "Cross Dissolve",
    "category": "simple",
    "position": "end",
    "alignment": "center",
}

# apply_grade.py copies its cubes into this folder of the library too: one place for own looks.
LOOK_FOLDER = "claude_looks"
LOOK_NODE = 1
# The measured LUT runs made their colour calls on this page and paused 1 s after the refresh;
# neither was tried otherwise.
LOOK_PAGE = "color"
LOOK_SETTLE_S = 1.0
GRADED_ROLES = ("picture", "insert")

T = TypeVar("T")


class BuildError(ResolveError):
    """Resolve did not do what the plan needs; the message says which step and what it read."""


@dataclass(frozen=True)
class LutShelf:
    """Resolve's LUT folder, the only place SetLUT takes a LUT from, and the pause after a
    refresh of its list."""

    root: Path
    pause: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if not isinstance(self.root, Path) or not self.root.is_absolute():
            raise ValueError(f"root must be an absolute Path, got {quoted(self.root)}")
        if not callable(self.pause):
            raise ValueError(f"pause must be callable, got {quoted(self.pause)}")


class _TimelineSettings(Protocol):
    """SetSetting and GetSetting work on a timeline in Resolve, but the stub lacks them."""

    def SetSetting(self, key: str, value: str) -> bool: ...

    def GetSetting(self, key: str) -> object: ...


@dataclass(frozen=True)
class Target:
    """The timeline a build made and the frame it starts at; plan frames are counted from it."""

    timeline: Timeline
    origin: int


@dataclass
class Progress:
    """What the build has done so far; after a failure it says how far the run got."""

    timeline: Timeline | None = None
    origin: int | None = None
    pictures: int = 0
    inserts: int = 0
    sound_pieces: int = 0
    dissolves: int = 0
    stems: int = 0
    captions: bool = False
    markers: list[int] = field(default_factory=list)
    refused_markers: int = 0
    findings: list[Finding] = field(default_factory=list)
    # The series LUT by the name SetLUT took, and how many items carry it.
    look: str | None = None
    graded: int = 0
    logos: int = 0
    titles: int = 0


def audio_track_problem(plan: ConformPlan) -> str | None:
    """Why the audio tracks of the plan cannot be added: too many, or a track whose sound has no
    single channel layout; None when they can."""
    top = max((track.index for track in require_plan(plan).audio_tracks), default=1)
    if top > MAX_AUDIO_TRACKS:
        return f"the plan uses audio track {top}, and this command adds at most {MAX_AUDIO_TRACKS}"
    return next((p for s in track_sounds(plan) if (p := s.problem()) is not None), None)


def video_track_problem(plan: ConformPlan) -> str | None:
    """Why the plan asks for more video tracks than this command adds, or None."""
    top = require_plan(plan).video_tracks
    if top > MAX_VIDEO_TRACKS:
        return f"the plan uses video track {top}, and this command adds at most {MAX_VIDEO_TRACKS}"
    return None


def _chunks(items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _count(value: object, what: str) -> int:
    reading = whole(value)
    if reading is None:
        raise BuildError(f"Resolve reported {quoted(value)} for {what}")
    return reading


def _reach(plan: ConformPlan) -> dict[str, int]:
    """For each shot file, the last source frame the plan reads from it."""
    reach: dict[str, int] = {}
    for shot in placed_shots(plan):
        reach[shot.media_key] = max(reach.get(shot.media_key, 0), shot.source_out)
    for insert in plan.inserts:
        reach[insert.media_key] = max(reach.get(insert.media_key, 0), insert.source_out)
    return reach


class ClipImporter:
    """Imports each file of the plan on its own and checks what Resolve made of it."""

    def __init__(self, pool: MediaPool, plan: ConformPlan, findings: list[Finding]) -> None:
        self._pool = pool
        self._plan = plan
        self._reach = _reach(plan)
        self._findings = findings

    def import_all(self) -> dict[str, MediaPoolItem]:
        """The pool item of every media key; a file that several keys use is imported once."""
        by_path: dict[str, MediaPoolItem] = {}
        clips: dict[str, MediaPoolItem] = {}
        for number, media in enumerate(self._plan.media):
            item = by_path.get(media.path)
            if item is None:
                item = by_path[media.path] = self._import(media)
            self._check(item, media, number)
            clips[media.key] = item
        LOG.info("imported %d file(s) for %d media entries", len(by_path), len(clips))
        return clips

    def _import(self, media: MediaFile) -> MediaPoolItem:
        # Plain path strings: the dict form returns None (ledger media-pool-import-dict-form-none).
        answer = self._pool.ImportMedia(cast("list[ImportClipInfo]", [media.path]))
        if not answer or len(answer) != 1 or answer[0] is None:
            raise BuildError(
                f"Resolve did not import {media.key} from {shown_path(Path(media.path))}: it "
                f"answered {len(answer or [])} clip(s) for one file; a path it cannot read "
                "answers nothing (ledger media-pool-import-empty-list)"
            )
        return answer[0]

    def _check(self, item: MediaPoolItem, media: MediaFile, number: int) -> None:
        kind = item.GetClipProperty("Type")
        what = f"{media.key} ({shown_path(Path(media.path))})"
        if media.kind == "audio":
            if kind != "Audio":
                raise BuildError(f"{what} is a sound file, but Resolve made a {quoted(kind)} clip")
            return
        if kind not in VIDEO_TYPES:
            raise BuildError(f"{what} is a video, but Resolve made a {quoted(kind)} clip of it")
        if media.has_audio and kind == "Video":
            raise BuildError(
                f"{what} has sound in the plan, but Resolve imported it without "
                "(ledger media-pool-aac-input-silent): run dvr-prepare"
            )
        self._check_frames(item, media, what)
        self._check_rate(item, media, number)

    def _check_frames(self, item: MediaPoolItem, media: MediaFile, what: str) -> None:
        """Placement takes its frame counts from Resolve (ledger media-pool-vfr-phone-clip-rate)."""
        frames = item.GetClipProperty("Frames")
        try:
            count = int(float(str(frames)))
        except (ValueError, OverflowError):
            raise BuildError(f"Resolve reports {quoted(frames)} as the frames of {what}") from None
        needed = self._reach.get(media.key, 0)
        if count < needed:
            raise BuildError(
                f"Resolve counts {count} frames in {what}, but the plan reads up to frame {needed}"
            )

    def _check_rate(self, item: MediaPoolItem, media: MediaFile, number: int) -> None:
        if media.fps is None:
            return
        try:
            read = float(str(item.GetClipProperty("FPS")))
        except ValueError:
            LOG.debug("no readable FPS for %s", media.key)
            return
        planned = float(Fraction(media.fps))
        if abs(read - planned) > RATE_TOLERANCE:
            self._findings.append(
                Finding(
                    "warn",
                    "clip_rate_differs",
                    f"/media/{number}",
                    f"Resolve reads {read:g} fps for {media.key}, the plan says {planned:g}",
                )
            )


class TimelineBuilder:
    """Imports the files, makes the timeline and places everything the plan lists on it."""

    def __init__(
        self,
        session: ResolveSession,
        stage: RunStage,
        plan: ConformPlan,
        srt_path: Path,
        *,
        luts: LutShelf | None = None,
    ) -> None:
        if not isinstance(srt_path, Path):
            raise ValueError(f"srt_path must be a Path, got {quoted(srt_path)}")
        # Also the check that the plan is a ConformPlan.
        problem = audio_track_problem(plan) or video_track_problem(plan)
        if problem is not None:
            raise ValueError(problem)
        if luts is not None and not isinstance(luts, LutShelf):
            raise ValueError(f"luts must be a LutShelf, got {quoted(luts)}")
        if plan.project.look is not None and luts is None:
            raise ValueError(
                "the plan puts the series LUT on the pictures, and no LUT folder was given"
            )
        self._luts = luts
        self._session = session
        self._stage = stage
        self._plan = plan
        self._sound = picture_sound(plan)
        self._subtypes = {s.track: s.subtype for s in track_sounds(plan) if s.subtype is not None}
        self._srt_path = srt_path
        self._graphics = GraphicsBuilder(session, stage, plan)
        self._clips: dict[str, MediaPoolItem] = {}
        self.progress = Progress()

    def build(self) -> Target:
        importer = ClipImporter(self._session.pool, self._plan, self.progress.findings)
        self._clips = importer.import_all()
        # Before the cut: making a title's carrier opens it, and the cut is opened last.
        self._graphics.prepare()
        target = self._create_timeline()
        self._add_tracks(
            target, "audio", max((t.index for t in self._plan.audio_tracks), default=1)
        )
        self._add_tracks(target, "video", self._plan.video_tracks)
        self._place_captions(target)
        self._place_pictures(target)
        self._place_picture_sound(target)
        self._place_inserts(target)
        self._place_graphics(target)
        self._place_added_sound(target)
        self._place_stems(target)
        # Last among the clips, as in the measured reel, which added its dissolves after the cut.
        self._place_dissolves(target)
        self._grade(target)
        self._place_markers(target)
        return target

    def _create_timeline(self) -> Target:
        name = self._stage.names.timeline(TIMELINE_ROLE)
        timeline = self._session.pool.CreateEmptyTimeline(name)
        require(timeline, f"create the timeline {name!r}")
        self.progress.timeline = timeline
        settings = cast(_TimelineSettings, timeline)
        # Order matters: custom settings first, then the size, the rate and the scaling, before
        # any clip.
        for key, value in self._plan.settings:
            if not settings.SetSetting(key, value):
                raise BuildError(_refused_setting(key, value))
        self._read_back_format(settings)
        self._session.activate(timeline)
        origin = _count(timeline.GetStartFrame(), "the start frame of the timeline")
        self.progress.origin = origin
        LOG.info("timeline %r made, it starts at frame %d", name, origin)
        return Target(timeline, origin)

    def _read_back_format(self, settings: _TimelineSettings) -> None:
        expected = dict(self._plan.settings)
        for key in (key for key in READ_BACK_KEYS if key in expected):
            actual = settings.GetSetting(key)
            if not same_setting(actual, expected[key]):
                raise BuildError(
                    f"the timeline reads {key}={actual!r} after it was set to {expected[key]!r}"
                )

    def _add_tracks(self, target: Target, kind: Literal["audio", "video"], wanted: int) -> None:
        """Adds tracks until there are `wanted`; a track that is absent would put a clip on V1.
        An audio track that plays sound is added with the subtype its files ask for."""
        timeline = target.timeline
        count = _count(timeline.GetTrackCount(kind), f"the number of {kind} tracks")
        while count < wanted:
            subtype = self._subtypes.get(count + 1) if kind == "audio" else None
            if subtype is None:
                require(timeline.AddTrack(kind), f"add {TRACK_WORDS[kind]}")
            else:
                require(timeline.AddTrack(kind, subtype), f"add {TRACK_WORDS[kind]} as {subtype}")
            grown = _count(timeline.GetTrackCount(kind), f"the number of {kind} tracks")
            if grown != count + 1:
                raise BuildError(
                    f"adding {TRACK_WORDS[kind]} took the count from {count} to {grown}"
                )
            count = grown
            if subtype is not None:
                check_subtype(timeline, count, subtype)
        LOG.info("the timeline has %d %s track(s)", count, kind)

    def _place_captions(self, target: Target) -> None:
        """Captions go first, on the empty timeline (ledger timeline-srt-needs-empty-timeline)."""
        if not self._plan.captions:
            return
        try:
            self._append_captions(target)
        except (ResolveError, ValueError, OSError) as error:
            # The pictures stand without captions, and a plan has no way to leave them out.
            LOG.warning("the captions were not placed: %s", error)
            message = f"the captions were not placed: {error}"
            self.progress.findings.append(
                Finding("warn", "captions_not_placed", "/captions", message)
            )

    def _append_captions(self, target: Target) -> None:
        cues = [SrtCue(c.start_frame, c.end_frame, c.text) for c in self._plan.captions]
        write_new_file(self._srt_path, cues_to_srt(cues, self._plan.project.timeline_fps))
        pool = self._session.pool
        imported = pool.ImportMedia(cast("list[ImportClipInfo]", [str(self._srt_path)]))
        if not imported or len(imported) != 1 or imported[0] is None:
            raise BuildError("Resolve did not import the caption file")
        item = imported[0]
        if item.GetClipProperty("Type") != "Subtitle":
            raise BuildError("Resolve did not take the caption file for subtitles")
        require(target.timeline.AddTrack("subtitle"), "add the subtitle track")
        placed = pool.AppendToTimeline(cast("list[AppendClipInfo]", [item]))
        if not placed:
            raise BuildError("Resolve placed no caption")
        self.progress.captions = True
        LOG.info("%d caption(s) placed", len(self._plan.captions))

    def _place_pictures(self, target: Target) -> None:
        for number, chunk in enumerate(_chunks(placed_shots(self._plan), PICTURE_CHUNK), start=1):
            infos = [self._picture_info(shot, target.origin) for shot in chunk]
            self._append_pictures(infos, chunk[0].shot_id, number)
            self.progress.pictures += len(infos)

    def _append_pictures(self, infos: list[AppendClipInfo], first: str, number: int) -> None:
        answer = self._session.pool.AppendToTimeline(infos)
        if (
            not isinstance(answer, list)
            or len(answer) < len(infos)
            or any(item is None for item in answer)
        ):
            raise BuildError(
                f"Resolve placed {len(answer or [])} of {len(infos)} pictures from shot "
                f"{first} (chunk {number}); a short answer means a picture is "
                "missing (ledger timeline-append-errored-chunk-lost-on-save)"
            )
        LOG.info("placed %d picture(s), chunk %d", len(infos), number)

    def _picture_info(self, shot: PlacedShot, origin: int) -> AppendClipInfo:
        info: AppendClipInfo = {
            "mediaPoolItem": self._clips[shot.media_key],
            "startFrame": shot.source_in,
            "endFrame": shot.source_out,
            "recordFrame": origin + shot.start_frame,
            "trackIndex": 1,
        }
        # Without a mediaType the sound of the picture comes with it and lands on A1; a picture
        # under an insert that plays instead, or muted, gets its sound placed apart.
        if shot.shot_id in self._sound.split:
            info["mediaType"] = PICTURE_ONLY
        return info

    def _place_dissolves(self, target: Target) -> None:
        """Each dissolve on the picture that ends at its cut; only a refused call stops the run,
        and the audit reads the spans back."""
        wanted = [segment for segment in self._plan.segments if segment.dissolve_in is not None]
        if not wanted:
            return
        ends = {whole(clip.GetEnd()): clip for clip in clips_on(target.timeline, "video", 1)}
        for segment in wanted:
            outgoing = ends.get(target.origin + segment.start_frame)
            what = f"the dissolve into shot {segment.shot_id} at frame {segment.start_frame}"
            if outgoing is None:
                raise BuildError(f"{what} has no picture on V1 ending at its cut")
            options: TransitionOptions = {**DISSOLVE, "duration": segment.dissolve_in}
            if not outgoing.AddTransition(options):
                raise BuildError(f"Resolve refused {what} ({segment.dissolve_in} frames)")
            self.progress.dissolves += 1
        LOG.info("%d dissolve(s) placed", self.progress.dissolves)

    def _place_inserts(self, target: Target) -> None:
        """Each insert goes on its own video track as a picture alone; its sound is placed apart."""
        for number, chunk in enumerate(_chunks(self._plan.inserts, PICTURE_CHUNK), start=1):
            infos = [self._insert_info(insert, target.origin) for insert in chunk]
            self._append_pictures(infos, chunk[0].shot_id, number)
            self.progress.inserts += len(infos)
        LOG.info("%d insert(s) placed over the pictures", self.progress.inserts)

    def _place_graphics(self, target: Target) -> None:
        """Logos and titles above the inserts, after them so a lower track is never moved."""
        self.progress.logos, self.progress.titles = self._graphics.place(
            target.timeline, target.origin
        )

    def _insert_info(self, insert: InsertPlacement, origin: int) -> AppendClipInfo:
        return {
            "mediaPoolItem": self._clips[insert.media_key],
            "startFrame": insert.source_in,
            "endFrame": insert.source_out,
            "recordFrame": origin + insert.start_frame,
            "trackIndex": insert.track,
            "mediaType": PICTURE_ONLY,
        }

    def _place_picture_sound(self, target: Target) -> None:
        """A1 around the inserts that play instead: the sound of the pictures cut, theirs put in;
        the sound of a muted take goes on as an item of its own, switched off."""
        for piece in self._sound.pieces:
            self._place_piece(piece, target.origin)

    def _place_piece(self, piece: SoundPiece, origin: int) -> None:
        what = f"the sound of {piece.owner} at frame {piece.start_frame}"
        item = self._append_sound(
            what, piece.media_key, 1, piece.start_frame, piece.source_in, piece.source_out, origin
        )
        if piece.muted:
            switch_off(item, what)
        self.progress.sound_pieces += 1

    def _place_added_sound(self, target: Target) -> None:
        for insert in self._plan.inserts:
            if insert.on_lane and insert.sound_track is not None:
                self._append_sound(
                    f"the sound of insert {insert.shot_id}",
                    insert.media_key,
                    insert.sound_track,
                    insert.start_frame,
                    insert.source_in,
                    insert.source_out,
                    target.origin,
                )
                self.progress.sound_pieces += 1

    def _place_stems(self, target: Target) -> None:
        for stem in self._plan.stems:
            self._place_stem(stem, target.origin)

    def _place_stem(self, stem: StemPlacement, origin: int) -> None:
        item = self._append_sound(
            f"stem {stem.stem_id}",
            stem.media_key,
            stem.track,
            stem.start_frame,
            stem.source_in,
            stem.source_out,
            origin,
        )
        # A lead cut at frame 0 plays the file from inside; the sandbox read an audio file's source
        # frames back in timeline frames, as asked (ledger timeline-append-audio-range-unit).
        source = whole(item.GetSourceStartFrame())
        if source != stem.source_in:
            raise BuildError(
                f"stem {stem.stem_id} plays its file from frame {source}, the plan says "
                f"{stem.source_in}"
            )
        if stem.gain_db is not None:
            set_volume(item, stem.gain_db, f"stem {stem.stem_id}")
        self.progress.stems += 1
        LOG.info("stem %s placed on A%d", stem.stem_id, stem.track)

    def _append_sound(
        self,
        what: str,
        media_key: str,
        track: int,
        start_frame: int,
        source_in: int,
        source_out: int,
        origin: int,
    ) -> TimelineItem:
        """An audio-only item, read back at once; its range counts timeline frames, end exclusive
        (ledger timeline-append-audio-range-unit)."""
        info: AppendClipInfo = {
            "mediaPoolItem": self._clips[media_key],
            "startFrame": source_in,
            "endFrame": source_out,
            "mediaType": AUDIO_ONLY,
            "trackIndex": track,
            "recordFrame": origin + start_frame,
        }
        answer = self._session.pool.AppendToTimeline([info])
        if not isinstance(answer, list) or len(answer) != 1 or answer[0] is None:
            raise BuildError(f"Resolve placed {len(answer or [])} item(s) for {what}")
        item = answer[0]
        start, length = whole(item.GetStart()), whole(item.GetDuration())
        at = None if start is None else start - origin
        frames = source_out - source_in
        if at != start_frame or length != frames:
            raise BuildError(
                f"{what} landed at frame {at} for {length} frames, the plan says "
                f"frame {start_frame} for {frames} (an audio-only append counts its range in "
                "timeline frames, ledger timeline-append-audio-range-unit)"
            )
        return item

    def _grade(self, target: Target) -> None:
        """The series LUT on node 1 of every picture and insert of the episode; the intro, the
        outro and the shots marked graded keep their own grade."""
        look, luts = self._plan.project.look, self._luts
        if look is None or luts is None:
            return
        name = self._install(Path(look.path), look.sha256, luts.root)
        back = str(self._session.resolve.GetCurrentPage())
        self._session.open_page(LOOK_PAGE)
        require(self._session.project.RefreshLUTList(), "refresh the LUT list")
        luts.pause(LOOK_SETTLE_S)
        self.progress.look = name
        project = self._plan.project
        # The series' own clips and footage that was graded already keep the grade they have.
        kept = {project.intro, project.outro, *project.graded}
        for placed in placed_items(target.timeline, self._plan):
            if placed.planned.role in GRADED_ROLES and placed.planned.key.owner not in kept:
                self._set_lut(placed.clip, name, placed.planned.key.label)
        self._session.open_page(back)
        LOG.info("the LUT %s is on %d item(s)", name, self.progress.graded)

    def _install(self, path: Path, sha256: str, root: Path) -> str:
        """Copies the planned LUT into Resolve's folder under a name of its text; only the bytes
        the plan hashed are copied."""
        shown = f"the series LUT {shown_path(path)}"
        try:
            data = path.read_bytes()
        except OSError as error:
            raise BuildError(f"{shown} cannot be read ({error.strerror or error})") from error
        if hashlib.sha256(data).hexdigest() != sha256:
            raise BuildError(f"{shown} has other content than when planned; plan again")
        try:
            text = data.decode("ascii")
            library = LutLibrary(LOOK_FOLDER, root / LOOK_FOLDER, root)
            return library.install(safe_stem(path.stem), text)
        except (UnicodeDecodeError, ValueError) as error:
            raise BuildError(f"{shown} cannot go into Resolve's LUT folder: {error}") from error

    def _set_lut(self, item: TimelineItem, name: str, label: str) -> None:
        graph = item.GetNodeGraph()
        if graph is None:
            raise BuildError(f"Resolve gave no node graph for {label}, so its LUT was not set")
        if not graph.SetLUT(LOOK_NODE, name):
            raise BuildError(
                f"Resolve refused the LUT {name} on {label}: SetLUT takes only a LUT inside its "
                "own LUT folder, listed by a refresh (ledger colour-lut-must-be-in-library)"
            )
        found = graph.GetLUT(LOOK_NODE)
        if found != name:
            raise BuildError(f"{label} reads the LUT {quoted(found)} back, not {name}")
        self.progress.graded += 1

    def _place_markers(self, target: Target) -> None:
        for number, marker in enumerate(self._plan.markers):
            args = (marker.frame, marker.color, marker.name, marker.note, marker.duration)
            if target.timeline.AddMarker(*args):
                self.progress.markers.append(number)
                continue
            self.progress.refused_markers += 1
            self.progress.findings.append(
                Finding(
                    "warn",
                    "marker_refused",
                    f"/markers/{number}",
                    f"Resolve refused the marker at frame {marker.frame}",
                )
            )
        LOG.info(
            "%d marker(s) placed, %d refused",
            len(self.progress.markers),
            self.progress.refused_markers,
        )


def _refused_setting(key: str, value: str) -> str:
    text = f"Resolve refused the timeline setting {key}={value!r}"
    if key == "timelineFrameRate":
        text += (
            ": the frame rate of a project is fixed by its first timeline (ledger "
            "timeline-frame-rate-fixed); plan again at the rate the project uses"
        )
    return text
