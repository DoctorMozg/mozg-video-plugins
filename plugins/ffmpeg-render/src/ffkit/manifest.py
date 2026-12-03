"""The parts of a bound assembly manifest the render reads, as typed values with the schema's
defaults. Only the fields a render uses are read; the schema stays the contract's own check."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ffkit.errors import ManifestError
from ffkit.voice import STEM_FILTERS

LOG = logging.getLogger(__name__)

# The major version this reader was written for; a test fails when the shipped contract moves on.
SUPPORTED_MAJOR = "1"
CONTRACT_COPY = (
    Path(__file__).resolve().parents[2] / "data" / "contracts" / "assembly-manifest.schema.json"
)
USABLE_STATUSES = ("ok", "stale")

Origin = Literal["generated", "footage", "title", "still"]
Fit = Literal["fill", "fit", "crop"]
InsertSound = Literal["under", "add", "own", "duck"]
TakeSound = Literal["by_content", "all", "none"]
Fallback = Literal["black", "hold", "title", "skip"]
Criticality = Literal["must", "should", "may"]
StemKind = Literal["voice", "music", "sfx", "ambience", "native"]
AudioContent = Literal["none", "ambience", "speech_lipsync", "sync_sfx"]

Entry = Mapping[str, object]


@dataclass(frozen=True, kw_only=True)
class Shot:
    shot_id: str
    scene_id: str
    order: int
    index: int
    origin: Origin
    status: str
    planned_s: float
    file: Path | None
    source_frames: tuple[int, int] | None
    source_seconds: tuple[float, float] | None
    transition_in: str
    audio_content: AudioContent
    # False when the manifest leaves audio_content out: the shot may carry speech all the same.
    audio_stated: bool
    criticality: Criticality
    fallback: Fallback
    insert_over: str | None
    at_s: float
    insert_sound: InsertSound
    graded: bool
    generation_provider: str | None = None
    sha256: str | None = None
    # What a crop to another aspect keeps in the frame: faces, the product or both.
    keep_in_frame: tuple[str, ...] = ()

    @property
    def is_insert(self) -> bool:
        return self.insert_over is not None

    @property
    def usable(self) -> bool:
        return self.status in USABLE_STATUSES and self.file is not None and self.origin != "title"


@dataclass(frozen=True, kw_only=True)
class Stem:
    stem_id: str
    kind: StemKind
    status: str
    index: int
    file: Path | None
    shot_id: str | None
    offset_s: float
    duration_s: float | None
    gain_db: float
    duck_priority: int | None
    lip_sync: bool
    lead_s: float
    tail_s: float
    bed_for: tuple[str, ...]
    target_lufs: float | None = None
    filter: str | None = None
    trim_from_s: float = 0.0
    fade_in_s: float = 0.0
    fade_out_s: float = 0.0
    loop: bool = False
    sha256: str | None = None

    @property
    def is_bed(self) -> bool:
        return bool(self.bed_for)


@dataclass(frozen=True)
class TitleCue:
    """A title cue of a shot: the text a title card of that shot shows."""

    shot_id: str
    text: str
    start_s: float
    index: int


@dataclass(frozen=True)
class SeriesLook:
    file: Path
    kind: Literal["lut", "drx"]


@dataclass(frozen=True, kw_only=True)
class Project:
    name: str | None
    fps: float
    width: int
    height: int
    audio_rate: int
    fit: Fit
    take_sound: TakeSound
    gap_policy: Fallback
    loudness_lufs: float | None
    look: SeriesLook | None
    # The series an episode belongs to; its files go to a folder of this name.
    series_id: str | None = None


# Words on screen that only a title card or a graphics file shows; the cues of an ad are drawn
# from the manifest itself.
TEXT_CUE_KINDS = frozenset({"title", "on_screen_text"})
AD_CUE_KINDS = ("end_card", "legal")
AdCueKind = Literal["end_card", "legal"]


@dataclass(frozen=True)
class Brand:
    """The brand kit of an ad: the end card is drawn in its colours, font and logo."""

    name: str
    logo: Path | None
    font: Path | None
    colours: tuple[str, ...]
    # Padding around the logo as a fraction of its drawn height; read by `graphics keepout`.
    clear_zone: float | None = None


@dataclass(frozen=True)
class AdCue:
    """An end card, with the call to action and where it points, or a legal super, with its line;
    and when it shows."""

    kind: AdCueKind
    cue_id: str
    text: str
    link: str | None
    shot_id: str | None
    start_s: float
    end_s: float


@dataclass(frozen=True)
class CaptionCue:
    """A caption of what is said: its words and when they show, on the timeline or, with a
    shot, from the start of that shot."""

    cue_id: str
    text: str
    shot_id: str | None
    start_s: float
    end_s: float


LogoPosition = Literal["top_left", "top_right", "bottom_left", "bottom_right", "center"]


@dataclass(frozen=True)
class LogoCue:
    """A logo held over the picture, such as a watermark: where it sits, its width as a fraction
    of the frame's, its fades and when it shows."""

    cue_id: str
    file: Path
    position: LogoPosition
    size: float
    fade_in_s: float
    fade_out_s: float
    shot_id: str | None
    start_s: float
    end_s: float


@dataclass(frozen=True)
class Manifest:
    manifest_id: str
    path: Path
    project: Project
    shots: tuple[Shot, ...]
    stems: tuple[Stem, ...]
    titles: tuple[TitleCue, ...]
    # Every cue that puts words on screen, title and on_screen_text alike, drawn or not.
    text_cues: int = 0
    ad_cues: tuple[AdCue, ...] = ()
    brand: Brand | None = None
    logo_cues: tuple[LogoCue, ...] = ()
    captions: tuple[CaptionCue, ...] = ()

    @property
    def main_line(self) -> tuple[Shot, ...]:
        return _by_order(shot for shot in self.shots if not shot.is_insert)

    @property
    def inserts(self) -> tuple[Shot, ...]:
        """By order, which is the order they stack in: a later one is on top."""
        return _by_order(shot for shot in self.shots if shot.is_insert)


def _by_order(shots: Iterable[Shot]) -> tuple[Shot, ...]:
    return tuple(sorted(shots, key=lambda shot: (shot.order, shot.index)))


def shipped_contract_version() -> str:
    """The version of the assembly-manifest contract copy that ships with the plugin."""
    schema = json.loads(CONTRACT_COPY.read_text(encoding="utf-8"))
    return str(schema["properties"]["contract_version"]["const"])


def _fail(where: str, message: str) -> ManifestError:
    return ManifestError(f"manifest {where}: {message}")


def _require(entry: Entry, key: str, where: str) -> object:
    if key not in entry:
        raise _fail(where, f"{key} is missing")
    return entry[key]


def _text(entry: Entry, key: str, where: str, *, required: bool = False) -> str | None:
    value = _require(entry, key, where) if required else entry.get(key)
    if value is None:
        if required:
            raise _fail(where, f"{key} must be a non-empty text, got null")
        return None
    if not isinstance(value, str) or not value:
        raise _fail(where, f"{key} must be a non-empty text, got {value!r}")
    return value


def _number(entry: Entry, key: str, where: str, default: float | None = None) -> float:
    value = entry.get(key, default)
    if value is None:
        raise _fail(where, f"{key} is missing")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _fail(where, f"{key} must be a number, got {value!r}")
    return float(value)


def _seconds(entry: Entry, key: str, where: str) -> float:
    value = _number(entry, key, where, 0.0)
    if value < 0:
        raise _fail(where, f"{key} cannot be negative, got {value!r}")
    return value


def _flag(entry: Entry, key: str, where: str) -> bool:
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise _fail(where, f"{key} must be true or false, got {value!r}")
    return value


def _target_lufs(entry: Entry, where: str) -> float | None:
    if "target_lufs" not in entry:
        return None
    value = _number(entry, "target_lufs", where)
    if value > 0:
        raise _fail(where, f"target_lufs is a loudness of 0 LUFS or below, got {value!r}")
    return value


def _stem_filter(entry: Entry, where: str) -> str | None:
    name = _text(entry, "filter", where)
    if name is not None and name not in STEM_FILTERS:
        raise _fail(where, f"filter must be one of {', '.join(STEM_FILTERS)}, got {name!r}")
    return name


def _whole(entry: Entry, key: str, where: str) -> int | None:
    value = entry.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(where, f"{key} must be a whole number, got {value!r}")
    return value


def _pair(entry: Entry, first: str, last: str, where: str) -> tuple[float, float] | None:
    if first not in entry and last not in entry:
        return None
    return _number(entry, first, where), _number(entry, last, where)


class _Reader:
    def __init__(self, path: Path, document: Entry) -> None:
        self._base = path.parent
        self._root = self._base
        self._document = document

    def _path(self, text: str | None) -> Path | None:
        if text is None:
            return None
        found = Path(text)
        return found if found.is_absolute() else (self._root / found)

    def _project(self) -> Project:
        block = _require(self._document, "project", "root")
        if not isinstance(block, Mapping):
            raise _fail("project", "must be an object")
        where = "project"
        root = _text(block, "media_root", where)
        if root is not None:
            self._root = (self._base / root).resolve()
        shots = self._document.get("shots")
        generated = isinstance(shots, list) and any(
            isinstance(s, Mapping) and s.get("origin") == "generated" for s in shots
        )
        # The contract's default is fill for a manifest with a generated take; for footage alone
        # it leaves the editor's own setting, which here is to keep the whole picture.
        fit = cast("Fit", block.get("fit", "fill" if generated else "fit"))
        look = None
        series = block.get("series")
        series_id = (
            _text(cast("Entry", series), "series_id", "project.series", required=True)
            if isinstance(series, Mapping)
            else None
        )
        if isinstance(series, Mapping) and isinstance(series.get("look"), Mapping):
            raw = cast("Entry", series["look"])
            kind = cast("Literal['lut', 'drx']", raw.get("kind"))
            look_file = self._path(_text(raw, "file", "project.series.look", required=True))
            assert look_file is not None
            look = SeriesLook(look_file, kind)
        target = block.get("loudness_target")
        lufs = (
            _number(target, "integrated_lufs", "project.loudness_target")
            if isinstance(target, Mapping)
            else None
        )
        rate = _whole(block, "audio_rate", where)
        return Project(
            name=_text(block, "name", where),
            fps=_number(block, "timeline_fps", where),
            width=int(_number(block, "width", where)),
            height=int(_number(block, "height", where)),
            audio_rate=48000 if rate is None else rate,
            fit=fit,
            take_sound=cast("TakeSound", block.get("take_sound", "by_content")),
            gap_policy=cast("Fallback", block.get("gap_policy", "black")),
            loudness_lufs=lufs,
            look=look,
            series_id=series_id,
        )

    def brand(self) -> Brand | None:
        block = self._document.get("project")
        found = block.get("brand") if isinstance(block, Mapping) else None
        if not isinstance(found, Mapping):
            return None
        where = "project.brand"
        files = {
            key: self._path(
                _text(cast("Entry", found[key]), "file", f"{where}.{key}", required=True)
            )
            for key in ("logo", "font")
            if isinstance(found.get(key), Mapping)
        }
        colours = found.get("colours", [])
        return Brand(
            name=cast("str", _text(found, "name", where, required=True)),
            logo=files.get("logo"),
            font=files.get("font"),
            colours=tuple(str(each) for each in cast("list[object]", colours)),
            clear_zone=_seconds(found, "clear_zone", where) if "clear_zone" in found else None,
        )

    def ad_cue(self, index: int, cue: Entry) -> AdCue:
        where = f"cues[{index}]"
        return AdCue(
            kind=cast("AdCueKind", cue["kind"]),
            cue_id=cast("str", _text(cue, "cue_id", where, required=True)),
            text=cast("str", _text(cue, "text", where, required=True)),
            link=_text(cue, "link", where),
            shot_id=_text(cue, "shot_id", where),
            start_s=_number(cue, "start_s", where),
            end_s=_number(cue, "end_s", where),
        )

    def caption_cue(self, index: int, cue: Entry) -> CaptionCue:
        where = f"cues[{index}]"
        found = CaptionCue(
            cue_id=cast("str", _text(cue, "cue_id", where, required=True)),
            text=cast("str", _text(cue, "text", where, required=True)),
            shot_id=_text(cue, "shot_id", where),
            start_s=_number(cue, "start_s", where),
            end_s=_number(cue, "end_s", where),
        )
        if found.end_s <= found.start_s:
            raise _fail(where, f"end_s {found.end_s:g} must come after start_s {found.start_s:g}")
        return found

    def logo_cue(self, index: int, cue: Entry) -> LogoCue:
        where = f"cues[{index}]"
        logo = _require(cue, "logo", where)
        if not isinstance(logo, Mapping):
            raise _fail(where, f"logo must be an object, got {logo!r}")
        inner = f"{where}.logo"
        fade = logo.get("fade", {})
        if not isinstance(fade, Mapping):
            raise _fail(inner, f"fade must be an object, got {fade!r}")
        return LogoCue(
            cue_id=cast("str", _text(cue, "cue_id", where, required=True)),
            file=cast("Path", self._path(_text(logo, "file", inner, required=True))),
            position=cast("LogoPosition", _text(logo, "position", inner, required=True)),
            size=_number(logo, "size", inner),
            fade_in_s=_seconds(fade, "in_s", f"{inner}.fade"),
            fade_out_s=_seconds(fade, "out_s", f"{inner}.fade"),
            shot_id=_text(cue, "shot_id", where),
            start_s=_number(cue, "start_s", where),
            end_s=_number(cue, "end_s", where),
        )

    def shot(self, index: int, entry: Entry, gap_policy: Fallback) -> Shot:
        where = f"shots[{index}]"
        generation = entry.get("generation")
        return Shot(
            shot_id=cast("str", _text(entry, "shot_id", where, required=True)),
            scene_id=cast("str", _text(entry, "scene_id", where, required=True)),
            order=int(_number(entry, "order", where)),
            index=index,
            origin=cast("Origin", _text(entry, "origin", where, required=True)),
            status=cast("str", _text(entry, "status", where, required=True)),
            planned_s=_number(entry, "planned_s", where),
            file=self._path(_text(entry, "file", where)),
            source_frames=_frame_range(entry, where),
            source_seconds=_pair(entry, "in_s", "out_s", where),
            transition_in=str(entry.get("transition_in", "cut")),
            audio_content=cast("AudioContent", entry.get("audio_content", "none")),
            audio_stated="audio_content" in entry,
            criticality=cast("Criticality", entry.get("criticality", "should")),
            fallback=cast("Fallback", entry.get("fallback", gap_policy)),
            insert_over=_text(entry, "insert_over", where),
            at_s=_number(entry, "at_s", where, 0.0),
            insert_sound=cast("InsertSound", entry.get("insert_sound", "under")),
            graded=entry.get("graded") is True,
            sha256=_text(entry, "sha256", where),
            generation_provider=(
                _text(generation, "provider", f"{where}.generation")
                if isinstance(generation, Mapping)
                else None
            ),
            keep_in_frame=tuple(
                str(each) for each in cast("list[object]", entry.get("keep_in_frame", []))
            ),
        )

    def stem(self, index: int, entry: Entry) -> Stem:
        where = f"stems[{index}]"
        bed_for = entry.get("bed_for", [])
        priority = _whole(entry, "duck_priority", where)
        return Stem(
            stem_id=cast("str", _text(entry, "stem_id", where, required=True)),
            kind=cast("StemKind", _text(entry, "kind", where, required=True)),
            status=cast("str", _text(entry, "status", where, required=True)),
            index=index,
            file=self._path(_text(entry, "file", where)),
            shot_id=_text(entry, "shot_id", where),
            offset_s=_number(entry, "offset_s", where, 0.0),
            duration_s=_number(entry, "duration_s", where) if "duration_s" in entry else None,
            gain_db=_number(entry, "gain_db", where, 0.0),
            duck_priority=priority,
            lip_sync=entry.get("lip_sync") is True,
            lead_s=_number(entry, "lead_s", where, 0.0),
            tail_s=_number(entry, "tail_s", where, 0.0),
            bed_for=tuple(str(each) for each in cast("list[object]", bed_for)),
            target_lufs=_target_lufs(entry, where),
            filter=_stem_filter(entry, where),
            trim_from_s=_seconds(entry, "trim_from_s", where),
            fade_in_s=_seconds(entry, "fade_in_s", where),
            fade_out_s=_seconds(entry, "fade_out_s", where),
            loop=_flag(entry, "loop", where),
            sha256=_text(entry, "sha256", where),
        )

    def read(self, path: Path) -> Manifest:
        document = self._document
        version = str(document.get("contract_version", ""))
        shipped = shipped_contract_version()
        if version.split(".")[0] != shipped.split(".")[0]:
            raise _fail(
                "root", f"contract_version {version!r} does not match the contract {shipped}"
            )
        project = self._project()
        entries = cast("list[Entry]", document.get("shots", []))
        shots = tuple(self.shot(i, entry, project.gap_policy) for i, entry in enumerate(entries))
        if not shots:
            raise _fail("root", "shots is empty, so there is no film to render")
        stems = tuple(
            self.stem(i, entry)
            for i, entry in enumerate(cast("list[Entry]", document.get("stems", [])))
        )
        cues = cast("list[Entry]", document.get("cues", []))
        titles = tuple(
            TitleCue(
                str(cue["shot_id"]), str(cue.get("text", "")), _number(cue, "start_s", "cue"), i
            )
            for i, cue in enumerate(cues)
            if cue.get("kind") == "title" and cue.get("shot_id")
        )
        return Manifest(
            manifest_id=cast("str", _text(document, "manifest_id", "root", required=True)),
            path=path,
            project=project,
            shots=shots,
            stems=stems,
            titles=titles,
            text_cues=sum(1 for cue in cues if cue.get("kind") in TEXT_CUE_KINDS),
            ad_cues=tuple(
                self.ad_cue(i, cue) for i, cue in enumerate(cues) if cue.get("kind") in AD_CUE_KINDS
            ),
            brand=self.brand(),
            logo_cues=tuple(
                self.logo_cue(i, cue) for i, cue in enumerate(cues) if cue.get("kind") == "logo"
            ),
            captions=tuple(
                self.caption_cue(i, cue)
                for i, cue in enumerate(cues)
                if cue.get("kind") == "caption"
            ),
        )


def _frame_range(entry: Entry, where: str) -> tuple[int, int] | None:
    first, last = _whole(entry, "source_in_frame", where), _whole(entry, "source_out_frame", where)
    return None if first is None or last is None else (first, last)


def load_manifest(path: Path) -> Manifest:
    """Reads a bound manifest; relative file paths start at its media_root, else its folder."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ManifestError(f"manifest not found: {path}") from error
    except (OSError, ValueError) as error:
        raise ManifestError(f"manifest {path} cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise ManifestError(f"manifest {path} must hold a JSON object")
    manifest = _Reader(path, document).read(path)
    LOG.info(
        "manifest %s: %d shot(s), %d stem(s), %d title cue(s)",
        manifest.manifest_id,
        len(manifest.shots),
        len(manifest.stems),
        len(manifest.titles),
    )
    return manifest
