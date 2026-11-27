"""The parts of a checked manifest the conform reads, as typed values with the schema's defaults."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, cast

from dvrkit.conform_values import Fallback, Fit, InsertSound, ShotKey, TakeSound
from dvrkit.probe_rules import AudioContent, Origin
from dvrkit.validate import is_number, is_whole

Status = Literal["planned", "ok", "missing", "refused", "stale"]
Transition = Literal["cut", "continuous", "dissolve"]
Criticality = Literal["must", "should", "may"]
ShotFallback = Literal["black", "hold", "title", "skip"]
ManifestStemKind = Literal["voice", "music", "sfx", "ambience", "native"]
CueKind = Literal["caption", "on_screen_text", "title", "logo", "end_card", "legal"]
LogoPosition = Literal["top_left", "top_right", "bottom_left", "bottom_right", "center"]
LookKind = Literal["lut", "drx"]

Entry = Mapping[str, object]

# The QC code bind gives a stretch of a refused take that shows none of its faults.
CLEAN_WINDOW = "clean_window"
# Windows are written to the microsecond, so a span holds a window that differs by less.
_WINDOW_SLACK_S = 1e-6


@dataclass(frozen=True, kw_only=True)
class Shot:
    """One shot of the manifest; `index` is its place in the list, as the /shots/N pointer says."""

    index: int
    shot_id: str
    scene_id: str
    order: int
    origin: Origin
    status: Status
    planned_s: float
    file: str | None
    sha256: str | None
    source_frames: tuple[int, int] | None
    source_seconds: tuple[float, float] | None
    transition_in: Transition
    audio_content: AudioContent
    # False when the manifest leaves audio_content out: the shot may carry speech all the same.
    audio_stated: bool = True
    criticality: Criticality
    fallback: ShotFallback
    take_from: str | None = None
    insert_over: str | None = None
    at_s: float = 0.0
    insert_sound: InsertSound = "under"
    # The shot whose kept picture this generated shot covers, when it is a fill.
    fills: str | None = None
    key: ShotKey | None = None
    # True when the take was made against the song, so what it sings is heard from the song.
    song_sync: bool = False
    # True when the clip already carries its grade, so the series look is not laid over it.
    graded: bool = False
    # The stretches of the file that bind found clean, as its QC records name them.
    clean_spans: tuple[tuple[float, float], ...] = ()

    @property
    def pointer(self) -> str:
        return f"/shots/{self.index}"

    @property
    def is_insert(self) -> bool:
        return self.insert_over is not None

    @property
    def window(self) -> tuple[float, float] | None:
        """The part of its take a generated shot shows, in seconds; None for the plan's length."""
        return self.source_seconds if self.origin == "generated" else None

    @property
    def clean_window(self) -> tuple[float, float] | None:
        """The window of a refused take that bind found clean, which fills the shot's place.
        None unless the shot is refused with its file and a window one clean stretch holds."""
        window = self.window
        if self.status != "refused" or window is None or self.file is None or self.sha256 is None:
            return None
        held = any(
            start - _WINDOW_SLACK_S <= window[0] and window[1] <= end + _WINDOW_SLACK_S
            for start, end in self.clean_spans
        )
        return window if held else None

    def clean_fill_text(self, window: tuple[float, float]) -> str:
        """What the plan and the review page tell of a place filled from a refused take."""
        return (
            f"shot {self.shot_id} is refused and no take of it passed; its place is filled from "
            f"the clean window {window[0]:g} to {window[1]:g} s of the refused take"
        )


@dataclass(frozen=True, kw_only=True)
class Stem:
    """One audio stem of the manifest; a stem without an offset starts at 0. A bed names the scenes
    it plays under in `bed_for` and no shot; `lead_s` and `tail_s` carry it over a cut (J and L)."""

    index: int
    stem_id: str
    kind: ManifestStemKind
    status: Status
    file: str | None
    sha256: str | None
    shot_id: str | None
    offset_s: float
    duration_s: float | None
    gain_db: float | None
    duck_priority: int | None
    # The speech a lip-sync clip carries in its own sound, so the stem is never laid again.
    lip_sync: bool = False
    lead_s: float = 0.0
    tail_s: float = 0.0
    bed_for: tuple[str, ...] = ()

    @property
    def pointer(self) -> str:
        return f"/stems/{self.index}"

    @property
    def is_bed(self) -> bool:
        return bool(self.bed_for)


@dataclass(frozen=True)
class CueTemplate:
    """The Fusion title template a cue fills, and the text of every slot after the first."""

    file: str
    sha256: str
    fields: Mapping[str, str]


@dataclass(frozen=True)
class CueLogo:
    """The picture a logo cue shows, where it sits, its width as a fraction of the frame width and
    the seconds it fades in and out."""

    file: str
    sha256: str
    position: LogoPosition
    size: float
    fade_in_s: float
    fade_out_s: float


@dataclass(frozen=True, kw_only=True)
class Cue:
    """One cue of the manifest: a caption, a title, a text on the screen or a logo."""

    index: int
    cue_id: str
    kind: CueKind
    # Empty for a logo, which shows a picture and no text.
    text: str
    start_s: float
    end_s: float
    shot_id: str | None
    template: CueTemplate | None = None
    logo: CueLogo | None = None

    @property
    def pointer(self) -> str:
        return f"/cues/{self.index}"


@dataclass(frozen=True)
class VocalStem:
    """The voice alone of the song the piece is cut to, as a media path and its hash."""

    file: str
    sha256: str


@dataclass(frozen=True)
class SeriesLook:
    """The grade every episode of a series shares: a LUT file or a DaVinci grade still."""

    file: str
    sha256: str
    kind: LookKind


@dataclass(frozen=True)
class SeriesClip:
    """The intro or the outro every episode of a series shares, and its length in seconds."""

    file: str
    sha256: str
    length_s: float


@dataclass(frozen=True, kw_only=True)
class Series:
    """The series a cut is an episode of, and the files of its library the episode uses."""

    series_id: str
    episode: int
    look: SeriesLook | None = None
    intro: SeriesClip | None = None
    outro: SeriesClip | None = None


@dataclass(frozen=True)
class LoudnessTarget:
    """The loudness the master is made to; a target without a peak leaves the platform's."""

    integrated_lufs: float
    true_peak_dbtp: float | None = None


@dataclass(frozen=True, kw_only=True)
class Project:
    """The project block; the rate stays a float so a fractional one can be told apart."""

    name: str | None
    timeline_fps: float
    width: int
    height: int
    audio_rate: int
    gap_policy: Fallback
    # None leaves Resolve's own setting: a manifest of footage alone that states no fit.
    fit: Fit | None
    take_sound: TakeSound
    vocal_stem: VocalStem | None = None
    series: Series | None = None
    loudness_target: LoudnessTarget | None = None


@dataclass(frozen=True)
class ManifestView:
    manifest_id: str
    project: Project
    shots: tuple[Shot, ...]
    stems: tuple[Stem, ...]
    cues: tuple[Cue, ...]

    @property
    def main_line(self) -> tuple[Shot, ...]:
        """The shots that are not inserts, in the order they play; these make the timeline."""
        return _by_order(shot for shot in self.shots if not shot.is_insert)

    @property
    def inserts(self) -> tuple[Shot, ...]:
        """The inserts by order, which is the order they stack in: a later one is on top."""
        return _by_order(shot for shot in self.shots if shot.is_insert)


def _by_order(shots: Iterable[Shot]) -> tuple[Shot, ...]:
    return tuple(sorted(shots, key=lambda shot: (shot.order, shot.index)))


def _text(entry: Entry, key: str) -> str | None:
    value = entry.get(key)
    return value if isinstance(value, str) else None


def _number(entry: Entry, key: str) -> float | None:
    value = entry.get(key)
    return float(value) if is_number(value) else None


def _whole(entry: Entry, key: str) -> int | None:
    value = entry.get(key)
    return int(value) if is_whole(value) else None


def _frame_range(entry: Entry) -> tuple[int, int] | None:
    first, last = _whole(entry, "source_in_frame"), _whole(entry, "source_out_frame")
    return None if first is None or last is None else (first, last)


def _second_range(entry: Entry) -> tuple[float, float] | None:
    first, last = _number(entry, "in_s"), _number(entry, "out_s")
    return None if first is None or last is None else (first, last)


def _list(entry: Entry, key: str) -> list[object]:
    value = entry.get(key)
    return value if isinstance(value, list) else []


def _entries(document: Entry, section: str) -> list[Entry]:
    items = document.get(section)
    return cast("list[Entry]", items) if isinstance(items, list) else []


def _fit(block: Entry, shots: list[Entry]) -> Fit | None:
    """The contract's default is fill, since a generated take seldom has the size of the timeline;
    footage alone keeps Resolve's setting unless the manifest states one."""
    if "fit" in block:
        return cast("Fit", block["fit"])
    return "fill" if any(shot.get("origin") == "generated" for shot in shots) else None


def _vocal_stem(block: Entry) -> VocalStem | None:
    entry = block.get("vocal_stem")
    if not isinstance(entry, Mapping):
        return None
    return VocalStem(str(entry["file"]), str(entry["sha256"]))


def _block(entry: Entry, key: str) -> Entry | None:
    value = entry.get(key)
    return value if isinstance(value, Mapping) else None


def _series_clip(block: Entry, key: str) -> SeriesClip | None:
    entry = _block(block, key)
    if entry is None:
        return None
    return SeriesClip(
        str(entry["file"]), str(entry["sha256"]), float(cast("float", entry["length_s"]))
    )


def _series_look(block: Entry) -> SeriesLook | None:
    entry = _block(block, "look")
    if entry is None:
        return None
    return SeriesLook(str(entry["file"]), str(entry["sha256"]), cast("LookKind", entry["kind"]))


def _series(block: Entry) -> Series | None:
    entry = _block(block, "series")
    if entry is None:
        return None
    return Series(
        series_id=str(entry["series_id"]),
        episode=int(cast("int", entry["episode"])),
        look=_series_look(entry),
        intro=_series_clip(entry, "intro"),
        outro=_series_clip(entry, "outro"),
    )


def _loudness_target(block: Entry) -> LoudnessTarget | None:
    entry = _block(block, "loudness_target")
    if entry is None:
        return None
    return LoudnessTarget(
        float(cast("float", entry["integrated_lufs"])), _number(entry, "true_peak_dbtp")
    )


def _project(document: Entry) -> Project:
    block = cast("Entry", document["project"])
    rate = _whole(block, "audio_rate")
    name = _text(block, "name")
    return Project(
        # The schema takes any text, a blank one too, and a blank name names nothing.
        name=name if name is not None and name.strip() else None,
        timeline_fps=float(cast("float", block["timeline_fps"])),
        width=int(cast("int", block["width"])),
        height=int(cast("int", block["height"])),
        audio_rate=48000 if rate is None else rate,
        gap_policy=cast("Fallback", block.get("gap_policy", "black")),
        fit=_fit(block, _entries(document, "shots")),
        # The contract's default: a take is muted only where its shot says it carries no sound.
        take_sound=cast("TakeSound", block.get("take_sound", "by_content")),
        vocal_stem=_vocal_stem(block),
        series=_series(block),
        loudness_target=_loudness_target(block),
    )


def _shot(index: int, entry: Entry, gap_policy: Fallback) -> Shot:
    return Shot(
        index=index,
        shot_id=str(entry["shot_id"]),
        scene_id=str(entry["scene_id"]),
        order=int(cast("int", entry["order"])),
        origin=cast("Origin", entry["origin"]),
        status=cast("Status", entry["status"]),
        planned_s=float(cast("float", entry["planned_s"])),
        file=_text(entry, "file"),
        sha256=_text(entry, "sha256"),
        source_frames=_frame_range(entry),
        source_seconds=_second_range(entry),
        transition_in=cast("Transition", entry.get("transition_in", "cut")),
        audio_content=cast("AudioContent", entry.get("audio_content", "none")),
        audio_stated="audio_content" in entry,
        criticality=cast("Criticality", entry.get("criticality", "should")),
        fallback=cast("ShotFallback", entry.get("fallback", gap_policy)),
        take_from=_text(entry, "take_from"),
        insert_over=_text(entry, "insert_over"),
        at_s=_number(entry, "at_s") or 0.0,
        insert_sound=cast("InsertSound", entry.get("insert_sound", "under")),
        fills=_text(entry, "fills"),
        key=cast("ShotKey | None", _text(entry, "key")),
        song_sync=entry.get("song_sync") is True,
        graded=entry.get("graded") is True,
        clean_spans=_clean_spans(entry),
    )


def _clean_spans(entry: Entry) -> tuple[tuple[float, float], ...]:
    spans = []
    for record in _list(entry, "qc"):
        if not isinstance(record, Mapping) or record.get("code") != CLEAN_WINDOW:
            continue
        start, end = _number(record, "from_s"), _number(record, "to_s")
        if start is not None and end is not None:
            spans.append((start, end))
    return tuple(spans)


def _stem(index: int, entry: Entry) -> Stem:
    offset = _number(entry, "offset_s")
    return Stem(
        index=index,
        stem_id=str(entry["stem_id"]),
        kind=cast("ManifestStemKind", entry["kind"]),
        status=cast("Status", entry["status"]),
        file=_text(entry, "file"),
        sha256=_text(entry, "sha256"),
        shot_id=_text(entry, "shot_id"),
        offset_s=0.0 if offset is None else offset,
        duration_s=_number(entry, "duration_s"),
        gain_db=_number(entry, "gain_db"),
        duck_priority=_whole(entry, "duck_priority"),
        lip_sync=entry.get("lip_sync") is True,
        lead_s=_number(entry, "lead_s") or 0.0,
        tail_s=_number(entry, "tail_s") or 0.0,
        bed_for=tuple(str(scene) for scene in _list(entry, "bed_for")),
    )


def _cue(index: int, entry: Entry) -> Cue:
    return Cue(
        index=index,
        cue_id=str(entry["cue_id"]),
        kind=cast("CueKind", entry["kind"]),
        text=_text(entry, "text") or "",
        start_s=float(cast("float", entry["start_s"])),
        end_s=float(cast("float", entry["end_s"])),
        shot_id=_text(entry, "shot_id"),
        template=_cue_template(entry),
        logo=_cue_logo(entry),
    )


def _cue_template(entry: Entry) -> CueTemplate | None:
    block = _block(entry, "template")
    if block is None:
        return None
    fields = cast("Entry", block.get("fields") or {})
    return CueTemplate(
        str(block["file"]), str(block["sha256"]), {name: str(text) for name, text in fields.items()}
    )


def _cue_logo(entry: Entry) -> CueLogo | None:
    block = _block(entry, "logo")
    if block is None:
        return None
    fade = cast("Entry", block.get("fade") or {})
    return CueLogo(
        file=str(block["file"]),
        sha256=str(block["sha256"]),
        position=cast("LogoPosition", block["position"]),
        size=float(cast("float", block["size"])),
        fade_in_s=_number(fade, "in_s") or 0.0,
        fade_out_s=_number(fade, "out_s") or 0.0,
    )


def read_manifest(document: Mapping[str, object]) -> ManifestView:
    """The typed view of a manifest that passed the checks; the lists keep the manifest's order."""
    if not isinstance(document, Mapping):
        raise ValueError(f"document must be a mapping, got {type(document).__name__}")
    try:
        project = _project(document)
        return ManifestView(
            manifest_id=str(document["manifest_id"]),
            project=project,
            shots=tuple(
                _shot(index, entry, project.gap_policy)
                for index, entry in enumerate(_entries(document, "shots"))
            ),
            stems=tuple(_stem(i, entry) for i, entry in enumerate(_entries(document, "stems"))),
            cues=tuple(_cue(i, entry) for i, entry in enumerate(_entries(document, "cues"))),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"the manifest lacks what the checks guarantee: {error!r}") from error
