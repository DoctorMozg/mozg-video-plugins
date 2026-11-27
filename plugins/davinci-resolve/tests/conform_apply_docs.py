"""Plans, their files and a fake Resolve to build them in, for the tests of `dvr-conform apply`."""

from __future__ import annotations

import json
import threading
import time
import wave
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from conform_docs import (
    NOW,
    TITLE_SETTING,
    CountingHasher,
    ScriptedProber,
    sound_facts,
    video_facts,
)
from conftest import ScriptedProbe
from dvrkit.conform_apply import ApplyRequest, ApplyResult, ApplySources, ConformApplier
from dvrkit.conform_audio import track_sounds
from dvrkit.conform_build import LutShelf, TimelineBuilder
from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_model import SCALING_SETTING, ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions
from dvrkit.conform_sound import picture_sound
from dvrkit.conform_values import (
    LANE_SOUNDS,
    AudioTrack,
    Caption,
    Fit,
    InsertPlacement,
    InsertSound,
    LogoPlacement,
    ManifestRef,
    Marker,
    MediaFile,
    PlannedLook,
    ProjectInfo,
    Segment,
    Skipped,
    StemKind,
    StemPlacement,
    TitlePlacement,
)
from dvrkit.manifest_checks import Finding, media_path
from dvrkit.names import RunNames
from dvrkit.probe_rules import ProbeRules
from dvrkit.session import ResolveSession
from dvrkit.stage import RunStage
from resolve_fakes import (
    FakeClip,
    FakeFolder,
    FakeItem,
    FakeManager,
    FakeProject,
    FakeResolve,
    FakeTimeline,
    FakeUi,
    as_api,
)
from resolve_fakes.project import DEFAULT_SETTINGS
from resolve_fakes.timeline import VideoFile

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "contracts" / "assembly-manifest" / "examples"
PROJECT_NAME = "harbour"
FPS = 24
SIZE = (1920, 1080)
# A 1 kHz mono WAV keeps a stem of a few seconds under ten kilobytes.
WAV_RATE = 1000
WAV_HEADER = 44
STAND_IN_BYTES = 1000

Call = tuple[str, tuple[Any, ...]]
_PLAIN = (str, int, float, bool, bytes)


class CallLog:
    """The Resolve calls the code under test made, in order, with their arguments."""

    def __init__(self) -> None:
        self.calls: list[Call] = []

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def arguments(self, name: str) -> list[tuple[Any, ...]]:
        return [args for called, args in self.calls if called == name]


def _unwrapped(value: object) -> Any:  # noqa: ANN401
    if isinstance(value, Recorded):
        return value.target
    if isinstance(value, dict):
        return {key: _unwrapped(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(_unwrapped(item) for item in value)
    return value


def _wrapped(value: object, log: CallLog) -> Any:  # noqa: ANN401
    if value is None or isinstance(value, _PLAIN):
        return value
    if isinstance(value, list):
        return [_wrapped(item, log) for item in value]
    if isinstance(value, dict):
        return {key: _wrapped(item, log) for key, item in value.items()}
    return Recorded(value, log)


class Recorded:
    """Wraps a fake so that every method called on it, or on what it hands out, is logged."""

    def __init__(self, target: object, log: CallLog) -> None:
        self.target = target
        self._log = log

    def __getattr__(self, name: str) -> object:
        attribute = getattr(self.target, name)
        if not callable(attribute):
            return attribute

        def call(*args: object, **kwargs: object) -> object:
            self._log.calls.append((name, _unwrapped(args)))
            answer = attribute(*_unwrapped(args), **_unwrapped(kwargs))
            return _wrapped(answer, self._log)

        return call


@dataclass(frozen=True)
class ShotSpec:
    """One shot of a test plan: a gap when `missing`, else a file read from `source_in`."""

    shot_id: str
    frames: int = 24
    missing: bool = False
    source_in: int = 0
    sound: bool = True
    # The name of a file another shot already made, for two shots that read one file.
    file: str | None = None
    muted: bool | None = None
    dissolve_in: int | None = None


@dataclass(frozen=True)
class StemSpec:
    stem_id: str
    start: int
    frames: int
    track: int = 2
    kind: StemKind = "voice"
    gain_db: float | None = None
    duck_priority: int | None = None


@dataclass(frozen=True)
class InsertSpec:
    """One insert of a test plan, with a file of its own; `sound_track` is where its sound goes."""

    shot_id: str
    start: int
    frames: int = 12
    track: int = 2
    sound: InsertSound = "under"
    sound_track: int | None = None
    source_in: int = 0
    has_sound: bool = True


@dataclass(frozen=True)
class PlanSpec:
    shots: tuple[ShotSpec, ...] = (ShotSpec("a"), ShotSpec("b"))
    inserts: tuple[InsertSpec, ...] = ()
    # Ids of inserts the plan left out, as the planner does for one that has no place.
    left_out: tuple[str, ...] = ()
    stems: tuple[StemSpec, ...] = ()
    captions: tuple[Caption, ...] = ()
    markers: tuple[Marker, ...] = ()
    findings: tuple[Finding, ...] = ()
    # The files of the logos and templates are written by `write_plan` under the names given here.
    logos: tuple[LogoPlacement, ...] = ()
    titles: tuple[TitlePlacement, ...] = ()
    name: str = "plan.json"
    # The planner's default; None stands for a plan written before the fit.
    fit: Fit | None = "fill"
    # The text of a series LUT, written as `look.cube`; `framed` makes the first shot the intro and
    # the last the outro.
    look: str | None = None
    framed: bool = False
    # The shot ids whose footage already carries its grade, so the series LUT skips them.
    graded: tuple[str, ...] = ()


# Two shots around a gap, a voice and a bed, two captions and two markers: one of everything.
FULL = PlanSpec(
    shots=(ShotSpec("a", 24), ShotSpec("g", 12, missing=True), ShotSpec("b", 36, source_in=10)),
    stems=(StemSpec("v", 5, 30, 2, "voice", 0.0), StemSpec("m", 0, 72, 3, "music", -14.0, 2)),
    captions=(Caption("c1", 2, 20, "Hello"), Caption("c2", 40, 60, "Again")),
    markers=(Marker(0, "Yellow", "TEXT title", "HARBOUR", 12), Marker(30, "Blue", "beat", "", 1)),
)


@dataclass(frozen=True)
class PlanFiles:
    """A plan, the file it was written to, and the files it lists by media key."""

    plan: ConformPlan
    path: Path
    files: dict[str, Path]


def write_wav(path: Path, samples: int) -> None:
    with wave.open(str(path), "wb") as sink:
        sink.setnchannels(1)
        sink.setsampwidth(2)
        sink.setframerate(WAV_RATE)
        sink.writeframes(bytes(2 * samples))


def _shot_media(spec: ShotSpec, path: Path, frames: int, digest: str) -> MediaFile:
    return MediaFile(
        key=f"shot:{spec.shot_id}",
        path=str(path),
        sha256=digest,
        bytes=path.stat().st_size,
        kind="video",
        frames=frames,
        fps=f"{FPS}/1",
        width=SIZE[0],
        height=SIZE[1],
        has_audio=spec.sound,
        audio_codec="pcm_s24le" if spec.sound else None,
        audio_rate=48000 if spec.sound else None,
        audio_channels=2 if spec.sound else None,
    )


def _gap(spec: ShotSpec, start: int) -> Segment:
    return Segment(
        kind="gap",
        shot_id=spec.shot_id,
        scene_id="sc1",
        start_frame=start,
        frames=spec.frames,
        reason="status_missing",
        wanted_fallback="black",
    )


def _placed(spec: ShotSpec, start: int) -> Segment:
    return Segment(
        kind="shot",
        shot_id=spec.shot_id,
        scene_id="sc1",
        start_frame=start,
        frames=spec.frames,
        media_key=f"shot:{spec.shot_id}",
        source_in=spec.source_in,
        source_out=spec.source_in + spec.frames,
        muted=spec.muted,
        dissolve_in=spec.dissolve_in,
    )


def _pictures(folder: Path, shots: Sequence[ShotSpec]) -> tuple[list[Segment], list[MediaFile]]:
    needed: dict[str, int] = {}
    for spec in shots:
        if not spec.missing:
            name = spec.file or f"{spec.shot_id}.mov"
            needed[name] = max(needed.get(name, 0), spec.source_in + spec.frames)
    segments: list[Segment] = []
    media: list[MediaFile] = []
    cursor = 0
    for spec in shots:
        if spec.missing:
            segments.append(_gap(spec, cursor))
        else:
            name = spec.file or f"{spec.shot_id}.mov"
            path = folder / "media" / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(f"picture {name}".encode())
            media.append(_shot_media(spec, path, needed[name], sha256_of_file(path)))
            segments.append(_placed(spec, cursor))
        cursor += spec.frames
    return segments, media


def _inserts(
    folder: Path, inserts: Sequence[InsertSpec]
) -> tuple[list[InsertPlacement], list[MediaFile]]:
    placements: list[InsertPlacement] = []
    media: list[MediaFile] = []
    for spec in inserts:
        path = folder / "media" / f"{spec.shot_id}.mov"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(f"insert {spec.shot_id}".encode())
        shot = ShotSpec(spec.shot_id, spec.frames, source_in=spec.source_in, sound=spec.has_sound)
        media.append(_shot_media(shot, path, spec.source_in + spec.frames, sha256_of_file(path)))
        placements.append(
            InsertPlacement(
                shot_id=spec.shot_id,
                scene_id="sc1",
                media_key=f"shot:{spec.shot_id}",
                track=spec.track,
                start_frame=spec.start,
                frames=spec.frames,
                source_in=spec.source_in,
                source_out=spec.source_in + spec.frames,
                sound=spec.sound,
                sound_track=spec.sound_track,
            )
        )
    return placements, media


def _insert_lanes(inserts: Sequence[InsertSpec], first_free: int) -> list[AudioTrack]:
    """The lanes the `add` and `duck` inserts name, numbered by the order of their tracks."""
    tracks = sorted(
        {spec.sound_track for spec in inserts if spec.sound in LANE_SOUNDS and spec.sound_track}
    )
    assert all(track >= first_free for track in tracks), "an insert lane lies among the stem tracks"
    return [AudioTrack(track, "insert", lane) for lane, track in enumerate(tracks)]


def _sounds(
    folder: Path, stems: Sequence[StemSpec]
) -> tuple[list[StemPlacement], list[MediaFile], list[AudioTrack]]:
    placements: list[StemPlacement] = []
    media: list[MediaFile] = []
    kinds: dict[int, StemKind] = {}
    for spec in stems:
        path = folder / "media" / f"{spec.stem_id}.wav"
        path.parent.mkdir(exist_ok=True)
        write_wav(path, round((spec.frames + FPS) / FPS * WAV_RATE))
        key = f"stem:{spec.stem_id}"
        media.append(
            MediaFile(
                key=key,
                path=str(path),
                sha256=sha256_of_file(path),
                bytes=path.stat().st_size,
                kind="audio",
                has_audio=True,
                audio_codec="pcm_s16le",
                audio_rate=WAV_RATE,
                audio_channels=1,
            )
        )
        placements.append(
            StemPlacement(
                stem_id=spec.stem_id,
                kind=spec.kind,
                media_key=key,
                track=spec.track,
                start_frame=spec.start,
                source_in=0,
                source_out=spec.frames,
                gain_db=spec.gain_db,
                duck_priority=spec.duck_priority,
            )
        )
        kinds.setdefault(spec.track, spec.kind)
    lanes: dict[StemKind, int] = {}
    tracks: list[AudioTrack] = []
    for index in sorted(kinds):
        lane = lanes.get(kinds[index], 0)
        lanes[kinds[index]] = lane + 1
        tracks.append(AudioTrack(index, kinds[index], lane))
    return placements, media, tracks


def _project(folder: Path, spec: PlanSpec) -> ProjectInfo:
    look = None
    if spec.look is not None:
        path = folder / "series" / "look.cube"
        path.parent.mkdir(exist_ok=True)
        path.write_text(spec.look, encoding="ascii")
        look = PlannedLook(str(path), sha256_of_file(path))
    ends = (spec.shots[0].shot_id, spec.shots[-1].shot_id) if spec.framed else (None, None)
    return ProjectInfo(
        None,
        FPS,
        SIZE[0],
        SIZE[1],
        48000,
        spec.fit,
        look=look,
        intro=ends[0],
        outro=ends[1],
        graded=spec.graded,
    )


def write_plan(folder: Path, spec: PlanSpec) -> PlanFiles:
    """Makes the files a plan lists, the plan itself, and writes it next to them."""
    segments, pictures = _pictures(folder, spec.shots)
    inserts, insert_files = _inserts(folder, spec.inserts)
    placements, sounds, tracks = _sounds(folder, spec.stems)
    lanes = _insert_lanes(spec.inserts, max((t.index for t in tracks), default=1) + 1)
    plan = ConformPlan(
        created_at="2026-10-21T10:00:00Z",
        manifest=ManifestRef(str(folder / "manifest.json"), "a" * 64, "harbour"),
        prepared=None,
        project=_project(folder, spec),
        media=(*pictures, *insert_files, *sounds),
        segments=tuple(segments),
        inserts=tuple(inserts),
        logos=spec.logos,
        titles=spec.titles,
        skipped=tuple(Skipped(i, "sc1", "insert_past_end", insert=True) for i in spec.left_out),
        audio_tracks=(*tracks, *lanes),
        stems=tuple(placements),
        captions=spec.captions,
        markers=spec.markers,
        findings=spec.findings,
    )
    target = folder / spec.name
    target.write_text(plan.to_json(), encoding="utf-8")
    return PlanFiles(plan, target, {item.key: Path(item.path) for item in plan.media})


def lay_out(timeline: FakeTimeline, plan: ConformPlan) -> int:
    """Puts on a fake timeline what a correct build would leave there; gives the start frame."""
    origin = timeline.GetStartFrame()
    has_sound = {item.key for item in plan.media if item.has_audio}
    # The build sets the scaling with the size and rate, before any clip.
    timeline.format.update((key, value) for key, value in plan.settings if key == SCALING_SETTING)
    timeline.tracks["audio"] = max([1, *(track.index for track in plan.audio_tracks)])
    # The build adds A2 and up with the layout of their sound; A1 keeps the one a new timeline has.
    timeline.audio_subtypes.update(
        {s.track: s.subtype for s in track_sounds(plan) if s.track > 1 and s.subtype is not None}
    )
    timeline.tracks["video"] = plan.video_tracks
    # Each file comes into the pool once and its clips carry its name, as the build leaves them.
    named = {item.key: Path(item.path).name for item in plan.media}
    files = dict.fromkeys(item.path for item in plan.media)
    timeline.project.pool.root.clips += [FakeClip(Path(path).name, 0, path) for path in files]
    cut = picture_sound(plan)
    for segment in plan.segments:
        if segment.kind != "shot":
            continue
        assert segment.source_in is not None
        assert segment.source_out is not None
        assert segment.media_key is not None
        source = (segment.source_in, segment.source_out)
        begin, end = origin + segment.start_frame, origin + segment.end_frame
        name = named[segment.media_key]
        timeline.add(FakeItem(timeline, "video", 1, begin, end, source, name))
        if segment.dissolve_in is not None:
            head = begin - segment.dissolve_in // 2
            span = (head, head + segment.dissolve_in)
            timeline.add(FakeItem(timeline, "transition", 1, *span, (0, 0), "Cross Dissolve"))
        if segment.media_key in has_sound and segment.shot_id not in cut.split:
            timeline.add(FakeItem(timeline, "audio", 1, begin, end, source, name))
    for piece in cut.pieces:
        begin, end = origin + piece.start_frame, origin + piece.end_frame
        source = (piece.source_in, piece.source_out)
        sound = FakeItem(timeline, "audio", 1, begin, end, source, named[piece.media_key])
        sound.enabled = not piece.muted
        timeline.add(sound)
    for insert in plan.inserts:
        begin, end = origin + insert.start_frame, origin + insert.end_frame
        source, name = (insert.source_in, insert.source_out), named[insert.media_key]
        timeline.add(FakeItem(timeline, "video", insert.track, begin, end, source, name))
        if insert.on_lane and insert.sound_track is not None:
            timeline.add(FakeItem(timeline, "audio", insert.sound_track, begin, end, source, name))
    for graphic in plan.graphics:
        begin, end = origin + graphic.start_frame, origin + graphic.end_frame
        timeline.add(
            FakeItem(timeline, "video", graphic.track, begin, end, (0, graphic.frames), "x")
        )
    for stem in plan.stems:
        begin, end = origin + stem.start_frame, origin + stem.end_frame
        name = named[stem.media_key]
        sound = FakeItem(timeline, "audio", stem.track, begin, end, (0, stem.frames), name)
        if stem.gain_db is not None:
            sound.props["AudioVolume"] = stem.gain_db
        timeline.add(sound)
    if plan.captions:
        timeline.tracks["subtitle"] = 1
    for caption in plan.captions:
        begin, end = origin + caption.start_frame, origin + caption.end_frame
        timeline.add(FakeItem(timeline, "subtitle", 1, begin, end, (0, 0), caption.text))
    for marker in plan.markers:
        timeline.markers[marker.frame] = {
            "color": marker.color,
            "name": marker.name,
            "note": marker.note,
            "duration": marker.duration,
        }
    return origin


@pytest.fixture
def far_zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A local time zone nine hours from UTC, so that a stamp in local time would show."""
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def shift_one_frame(item: FakeItem) -> None:
    item.start += 1
    item.end += 1


def cut_one_frame(item: FakeItem) -> None:
    item.end -= 1


def _always(*args: object) -> bool:
    return True


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    name: str,
    behave: Callable[..., object],
) -> None:
    original = getattr(owner, name)

    def replaced(self: object, *args: object, **kwargs: object) -> object:
        return behave(lambda: original(self, *args, **kwargs), *args)

    monkeypatch.setattr(owner, name, replaced)


def answer_instead(
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    name: str,
    answer: object,
    when: Callable[..., bool] = _always,
) -> None:
    """Makes a method of a fake answer `answer` and do nothing, for the calls `when` picks."""
    _patch(monkeypatch, owner, name, lambda call, *args: answer if when(*args) else call())


def change_answer(
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    name: str,
    change: Callable[[Any], object],
    when: Callable[..., bool] = _always,
) -> None:
    """Lets a method of a fake do its work, then hands `change` of its answer back."""
    _patch(monkeypatch, owner, name, lambda call, *args: change(call()) if when(*args) else call())


def fail_instead(
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    name: str,
    error: BaseException,
    when: Callable[..., bool] = _always,
) -> None:
    """Makes a method of a fake raise `error` for the calls `when` picks."""

    def behave(call: Callable[[], object], *args: object) -> object:
        if when(*args):
            raise error
        return call()

    _patch(monkeypatch, owner, name, behave)


@dataclass
class World:
    """A folder, a fake Resolve at the plan's rate, and an applier wired to both."""

    folder: Path
    log: CallLog = field(default_factory=CallLog)
    stuck: threading.Event = field(default_factory=threading.Event)
    probe: ScriptedProbe = field(default_factory=ScriptedProbe)
    hasher: CountingHasher = field(default_factory=CountingHasher)
    connections: list[tuple[str, bool]] = field(default_factory=list)

    def __post_init__(self) -> None:
        ui = FakeUi()
        settings = {**DEFAULT_SETTINGS, "timelineFrameRate": float(FPS)}
        self.project = FakeProject(PROJECT_NAME, settings, ui=ui)
        # Resolve's LUT folder: a refresh lists what lies under it, and SetLUT takes nothing else.
        self.project.lut_root = self.folder / "LUT"
        self.luts = LutShelf(self.project.lut_root, self.pause)
        self.manager = FakeManager({PROJECT_NAME: self.project}, PROJECT_NAME)
        self.resolve = FakeResolve(self.manager, ui)
        self.recorded = as_api(Recorded(self.resolve, self.log))
        self.project.pool.measured_placement = True

    def pause(self, seconds: float) -> None:
        """A pause of the build, logged among the Resolve calls so that its place shows."""
        self.log.calls.append(("pause", (seconds,)))

    @property
    def sources(self) -> ApplySources:
        return ApplySources(
            self.connect, self.hasher, lambda: NOW, self.stuck.set, 0.005, self.luts
        )

    def connect(self, project_name: str, open_if_needed: bool = False) -> ResolveSession:
        self.connections.append((project_name, open_if_needed))
        return ResolveSession(self.recorded, project_name, dialogs=self.probe)

    def plan(self, spec: PlanSpec | None = None) -> PlanFiles:
        """Writes a plan and lets the fake Resolve read the video files it lists."""
        files = write_plan(self.folder, PlanSpec() if spec is None else spec)
        self.register(files.plan)
        return files

    def register(self, plan: ConformPlan) -> None:
        for item in plan.media:
            if item.kind == "video":
                assert item.frames is not None
                assert item.fps is not None
                video = VideoFile(item.frames, float(Fraction(item.fps)), item.has_audio)
                self.project.pool.files[item.path] = video
        for logo in plan.logos:
            self.project.pool.files[logo.file] = VideoFile(1, float(FPS), False, still=True)

    def request(
        self,
        files: PlanFiles,
        run: str = "r1",
        project: str = PROJECT_NAME,
        work_dir: Path | None = None,
    ) -> ApplyRequest:
        return ApplyRequest(
            files.path, project, run, files.path.parent if work_dir is None else work_dir
        )

    def apply(self, files: PlanFiles, run: str = "r1", **changes: Any) -> ApplyResult:  # noqa: ANN401
        return ConformApplier(self.sources).apply(self.request(files, run, **changes))

    def builder(self, files: PlanFiles, run: str = "r1") -> tuple[TimelineBuilder, RunStage]:
        session = self.connect(PROJECT_NAME)
        stage = RunStage(session, RunNames(run), ())
        srt = self.folder / f"{files.path.stem}.{run}.srt"
        return TimelineBuilder(session, stage, files.plan, srt, luts=self.luts), stage

    def build(self, files: PlanFiles, run: str = "r1") -> TimelineBuilder:
        """Runs the builder alone, inside the run bin; whatever it raises reaches the test."""
        builder, stage = self.builder(files, run)
        with stage.run_bin(create=True):
            builder.build()
        return builder

    def failing_build(self, files: PlanFiles, run: str = "r1") -> tuple[TimelineBuilder, Exception]:
        """Runs the builder, which must fail; gives it back with the error."""
        builder, stage = self.builder(files, run)
        with pytest.raises(Exception) as raised, stage.run_bin(create=True):  # noqa: PT011
            builder.build()
        return builder, raised.value

    def timeline(self, run: str = "r1") -> FakeTimeline:
        """The fake's own timeline of a run; the one its name asks for must exist."""
        name = RunNames(run).timeline("conform")
        found = [item for item in self.project.timelines if item.name.startswith(name)]
        assert len(found) == 1, f"expected one timeline named {name!r}, got {len(found)}"
        return found[0]

    def items(self, run: str, kind: str, track: int) -> list[tuple[int, int, tuple[int, int]]]:
        """(start, end, source) of the items on a track, counted from the timeline start."""
        timeline = self.timeline(run)
        origin = timeline.GetStartFrame()
        return [
            (item.start - origin, item.end - origin, item.source)
            for item in timeline.GetItemListInTrack(kind, track)
        ]

    def on_items(
        self, change: Callable[[FakeItem], object], kind: str, track: int | None = None
    ) -> None:
        """Calls `change` on each item of that kind (and track) the moment Resolve places it."""

        def hook(item: FakeItem) -> None:
            if item.kind == kind and track in (None, item.track):
                change(item)

        self.project.pool.on_new_item = hook

    def bin(self, run: str = "r1") -> FakeFolder:
        """The fake's own bin of a run."""
        name = RunNames(run).bin
        found = [folder for folder in self.project.pool.root.children if folder.name == name]
        assert len(found) == 1, f"expected one bin named {name!r}, got {len(found)}"
        return found[0]


class ExampleFolder:
    """An example manifest with stand-in files, hashed for real, and the plan made from it; the
    series block of an episode is left out, so the plan holds its main line alone."""

    def __init__(
        self,
        folder: Path,
        name: str = "generated-short",
        extra_shots: Sequence[dict[str, Any]] = (),
    ) -> None:
        self.folder = folder
        self.manifest = folder / "manifest.json"
        self.document = json.loads((EXAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8"))
        self.document["shots"].extend(extra_shots)
        self.document["project"].pop("series", None)
        self.prober = ScriptedProber()
        project = self.document["project"]
        size, fps = (project["width"], project["height"]), int(project["timeline_fps"])
        for entry in self.document["shots"]:
            if "file" in entry:
                path = self._stand_in(entry, wav=False)
                frames = round(entry["planned_s"] * fps) + 1
                self.prober.script[path] = video_facts(path, frames, fps=fps, size=size)
        for entry in self.document.get("stems", []):
            if "file" in entry:
                path = self._stand_in(entry, wav=True)
                self.prober.script[path] = sound_facts(path, entry.get("duration_s", 4) + 0.5)
        self.manifest.write_text(json.dumps(self.document), encoding="utf-8")

    def _stand_in(self, entry: dict[str, Any], *, wav: bool) -> Path:
        path = media_path(self.document, self.folder, str(entry["file"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        if wav:
            write_wav(path, (STAND_IN_BYTES - WAV_HEADER) // 2)
        else:
            path.write_bytes(path.name.encode().ljust(STAND_IN_BYTES, b"."))
        entry["sha256"] = sha256_of_file(path)
        return path

    def planner(self) -> ConformPlanner:
        return ConformPlanner(self.prober, sha256_of_file, lambda: NOW, ProbeRules())

    def files(self) -> PlanFiles:
        plan = self.planner().plan(self.manifest, PlanOptions())
        target = self.folder / "plan.json"
        target.write_text(plan.to_json(), encoding="utf-8")
        return PlanFiles(plan, target, {item.key: Path(item.path) for item in plan.media})


def graphic_files(folder: Path) -> tuple[Path, Path]:
    """A logo picture and a title template on disk, for the specs of the graphics tests."""
    logo, template = folder / "graphics" / "logo.png", folder / "graphics" / "title.setting"
    logo.parent.mkdir(exist_ok=True)
    logo.write_bytes(b"logo picture")
    template.write_text(TITLE_SETTING, encoding="utf-8")
    return logo, template
