"""The reel edit, a light way to a render for phone footage with speech: shots read from one or a
few sources, punch-ins, beds at levels per stretch and a burned caption file. `ReelPlanner` lays it
out through the same `Planner` as a manifest, so the graph and the render are shared."""

from __future__ import annotations

import atexit
import json
import logging
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ffkit.assfile import AssWriter, StyleError, StyleSheet
from ffkit.cutkind import PHRASE_END, cut_kind
from ffkit.effects import AppliedEffect, Catalogue, Selections
from ffkit.errors import ManifestError, PlanError, ProbeError
from ffkit.fonts import FONTS_DIR, FontFolder
from ffkit.layout import Span
from ffkit.manifest import Manifest, Project, Shot
from ffkit.plan import (
    AudioPart,
    Captions,
    Loudness,
    Piece,
    Planner,
    Punch,
    RenderPlan,
)
from ffkit.probe import Prober
from ffkit.timecode import seconds_to_frames, whole_rate
from ffkit.voice import DEFAULT_CHAIN, VOICE_CHAINS, voice_filters

LOG = logging.getLogger(__name__)

SCHEMA = "ffkit-reel/1"
# A reel cut is faded over this long on the sound: 10 ms hides a click on speech.
REEL_CUT_FADE_S = 0.010
# The sound fades out this long at the end of a phrase (not mid-sentence), where room tone under a
# 10 ms fade stops dead. Heuristic, one clip, UNTESTED elsewhere.
PHRASE_END_FADE_MS = 40.0
MAX_FADE_MS = 500.0
# Bed runs are cut mid-song, so each end is faded this long.
BED_FADE_S = 0.006
# Where a talking face sits: the middle, in the upper third.
DEFAULT_CENTRE = (0.5, 0.33)
DEFAULT_LUFS = -14.0
DEFAULT_TRUE_PEAK = -1.5
MAX_ZOOM = 4.0
# A J or L cut longer than this disorients (practice, UNTESTED), so it is refused; one over the
# warning length is kept but logged.
MAX_EDGE_S = 2.0
WARN_EDGE_S = 0.5
SCENE = "reel"
AUDIO_RATE = 48000

_TOP = {
    "schema",
    "size",
    "fps",
    "sources",
    "shots",
    "beds",
    "captions",
    "titles",
    "labels",
    "voice_chain",
    "fade_out_s",
    "loudness",
    "phrase_end_fade_ms",
}
_SHOT = {
    "id",
    "source",
    "in_s",
    "out_s",
    "frames",
    "zoom",
    "centre",
    "voice",
    "effect",
    "audio_lead_s",
    "audio_tail_s",
    "fade_out_ms",
}
_BED = {"file", "in_s", "from_s", "to_s", "gain_db"}
_CAPTIONS = {"file", "fonts_dir"}
_LOUDNESS = {"lufs", "true_peak"}
_TITLE = {"start_s", "end_s", "text", "style"}
_LABEL = _TITLE | {"position", "tilt_deg"}
DEFAULT_TITLE_STYLE = "title_box"
DEFAULT_LABEL_STYLE = "label_handwritten"
# The safe-zone preset whose top margin keeps overlay text clear of the interface of the app.
TOP_ZONE = "title_top_third"
MAX_TILT_DEG = 45.0


@dataclass(frozen=True)
class ReelShot:
    """One stretch of the reel: `frames` or up to `out_s` of `source`, from `in_s`."""

    shot_id: str
    source: str
    in_s: float
    out_s: float | None
    frames: int | None
    zoom: float
    centre: tuple[float, float]
    voice: bool
    effect: AppliedEffect | None
    # J cut: this shot's voice starts this long before its picture. L cut: it runs on this long
    # under the picture of the next shot.
    audio_lead_s: float = 0.0
    audio_tail_s: float = 0.0
    # Fade on the end of this shot's sound; None leaves it to the reel's `phrase_end_fade_ms`.
    fade_out_ms: float | None = None


@dataclass(frozen=True)
class ReelBed:
    """`file`, read from `in_s`, plays over `from_s` to `to_s` of the reel at `gain_db`."""

    file: Path
    in_s: float
    from_s: float
    to_s: float
    gain_db: float


@dataclass(frozen=True)
class ReelText:
    """A title or a label shown from `start_s` to `end_s` of the output, on a style of
    `data/text_styles.json`. `position` is [x, y] as fractions of the frame, the top centre of
    the text; without it the style's own margin decides."""

    start_s: float
    end_s: float
    text: str
    style: str
    position: tuple[float, float] | None = None
    tilt_deg: float = 0.0


@dataclass(frozen=True)
class ReelEdit:
    path: Path
    width: int
    height: int
    fps: float
    sources: Mapping[str, Path]
    shots: tuple[ReelShot, ...]
    beds: tuple[ReelBed, ...]
    captions: Captions | None
    texts: tuple[ReelText, ...]
    voice_chain: str
    fade_out_s: float
    lufs: float
    true_peak: float
    phrase_end_fade_ms: float = PHRASE_END_FADE_MS


class _Reader:
    """Checks a reel edit document field by field; every message names the file, the field
    and the value."""

    def __init__(self, path: Path, catalogue: Catalogue) -> None:
        self._path = path
        self._base = path.parent
        self._catalogue = catalogue

    def fail(self, where: str, message: str) -> ManifestError:
        return ManifestError(f"reel edit {self._path}: {where}: {message}")

    def _object(self, value: object, where: str, allowed: set[str]) -> Mapping[str, Any]:
        if not isinstance(value, dict):
            raise self.fail(where, f"must be an object, got {value!r}")
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise self.fail(
                where, f"unknown field(s) {', '.join(unknown)}; allowed: {sorted(allowed)}"
            )
        return value

    def _number(
        self,
        entry: Mapping[str, Any],
        key: str,
        where: str,
        *,
        default: float | None = None,
        low: float | None = None,
        high: float | None = None,
        above: float | None = None,
    ) -> float:
        value = entry.get(key, default)
        field = f"{where}.{key}"
        if value is None:
            raise self.fail(field, "is missing")
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self.fail(field, f"must be a number, got {value!r}")
        if low is not None and value < low:
            raise self.fail(field, f"must be at least {low:g}, got {value!r}")
        if high is not None and value > high:
            raise self.fail(field, f"must be at most {high:g}, got {value!r}")
        if above is not None and value <= above:
            raise self.fail(field, f"must be more than {above:g}, got {value!r}")
        return float(value)

    def _text(self, entry: Mapping[str, Any], key: str, where: str) -> str:
        value = entry.get(key)
        field = f"{where}.{key}"
        if value is None:
            raise self.fail(field, "is missing")
        if not isinstance(value, str) or not value:
            raise self.fail(field, f"must be a non-empty text, got {value!r}")
        return value

    def _file(self, text: str) -> Path:
        found = Path(text)
        return found if found.is_absolute() else self._base / found

    def read(self, document: object) -> ReelEdit:
        root = self._object(document, "root", _TOP)
        if root.get("schema") != SCHEMA:
            raise self.fail("schema", f"must be {SCHEMA!r}, got {root.get('schema')!r}")
        width, height = self._size(root.get("size"))
        sources = self._sources(root.get("sources"))
        shots = self._shots(root.get("shots"), sources)
        chain = root.get("voice_chain", DEFAULT_CHAIN)
        if chain not in VOICE_CHAINS:
            raise self.fail(
                "voice_chain", f"must be one of {', '.join(VOICE_CHAINS)}, got {chain!r}"
            )
        loud = self._object(root.get("loudness", {}), "loudness", _LOUDNESS)
        return ReelEdit(
            path=self._path,
            width=width,
            height=height,
            fps=self._number(root, "fps", "root", above=0, high=240),
            sources=sources,
            shots=shots,
            beds=self._beds(root.get("beds", [])),
            captions=self._captions(root.get("captions")),
            texts=self._texts(root),
            voice_chain=chain,
            fade_out_s=self._number(root, "fade_out_s", "root", default=0.0, low=0),
            lufs=self._number(loud, "lufs", "loudness", default=DEFAULT_LUFS, low=-70, high=0),
            true_peak=self._number(
                loud, "true_peak", "loudness", default=DEFAULT_TRUE_PEAK, low=-9, high=0
            ),
            phrase_end_fade_ms=self._number(
                root,
                "phrase_end_fade_ms",
                "root",
                default=PHRASE_END_FADE_MS,
                low=0,
                high=MAX_FADE_MS,
            ),
        )

    def _pair(self, value: object, where: str, wanted: str) -> list[Any]:
        if not isinstance(value, list) or len(value) != 2:
            raise self.fail(where, f"must be {wanted}, got {value!r}")
        if any(isinstance(n, bool) or not isinstance(n, int | float) for n in value):
            raise self.fail(where, f"must be {wanted}, got {value!r}")
        return value

    def _size(self, value: object) -> tuple[int, int]:
        pair = self._pair(value, "size", "[width, height] in whole pixels")
        if any(not isinstance(n, int) or n < 2 for n in pair):
            raise self.fail("size", f"must be [width, height] in whole pixels, got {value!r}")
        return pair[0], pair[1]

    def _sources(self, value: object) -> Mapping[str, Path]:
        if not isinstance(value, dict) or not value:
            raise self.fail("sources", f"must be an object of id to file, got {value!r}")
        return {str(key): self._file(self._text(value, key, "sources")) for key in value}

    def _centre(self, value: object, where: str) -> tuple[float, float]:
        if value is None:
            return DEFAULT_CENTRE
        x, y = (float(n) for n in self._pair(value, where, "[x, y] as fractions of the frame"))
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise self.fail(where, f"fractions must lie in 0..1, got {value!r}")
        return x, y

    def _effect(self, entry: Mapping[str, Any], index: int) -> AppliedEffect | None:
        if "effect" not in entry:
            return None
        where = f"shots[{index}].effect"
        try:
            applied = self._catalogue.apply(entry["effect"], where, "transition|shot|audio")
        except ManifestError as error:
            raise ManifestError(f"reel edit {self._path}: {error}") from error
        if applied.effect.kind == "transition" and index == 0:
            raise self.fail(where, "a transition joins two shots and the first has none before it")
        return applied

    def _shots(self, value: object, sources: Mapping[str, Path]) -> tuple[ReelShot, ...]:
        if not isinstance(value, list) or not value:
            raise self.fail("shots", f"must be a non-empty list, got {value!r}")
        found: list[ReelShot] = []
        for index, raw in enumerate(value):
            where = f"shots[{index}]"
            entry = self._object(raw, where, _SHOT)
            shot_id = self._text(entry, "id", where)
            if any(each.shot_id == shot_id for each in found):
                raise self.fail(f"{where}.id", f"repeats {shot_id!r}")
            source = self._text(entry, "source", where)
            if source not in sources:
                raise self.fail(
                    f"{where}.source", f"{source!r} is not in sources ({', '.join(sources)})"
                )
            if ("out_s" in entry) == ("frames" in entry):
                raise self.fail(where, "needs exactly one of out_s and frames")
            in_s = self._number(entry, "in_s", where, low=0)
            out_s = self._number(entry, "out_s", where, above=in_s) if "out_s" in entry else None
            frames = None
            if "frames" in entry:
                frames = int(self._number(entry, "frames", where, low=1))
                if frames != entry["frames"]:
                    raise self.fail(
                        f"{where}.frames", f"must be a whole number, got {entry['frames']!r}"
                    )
            voice = entry.get("voice", True)
            if not isinstance(voice, bool):
                raise self.fail(f"{where}.voice", f"must be true or false, got {voice!r}")
            found.append(
                ReelShot(
                    shot_id,
                    source,
                    in_s,
                    out_s,
                    frames,
                    self._number(entry, "zoom", where, default=1.0, low=1.0, high=MAX_ZOOM),
                    self._centre(entry.get("centre"), f"{where}.centre"),
                    voice,
                    self._effect(entry, index),
                    self._edge(entry, "audio_lead_s", where, voice),
                    self._edge(entry, "audio_tail_s", where, voice),
                    self._fade(entry, where),
                )
            )
        self._check_edges(found)
        return tuple(found)

    def _fade(self, entry: Mapping[str, Any], where: str) -> float | None:
        if "fade_out_ms" not in entry:
            return None
        return self._number(entry, "fade_out_ms", where, low=0, high=MAX_FADE_MS)

    def _edge(self, entry: Mapping[str, Any], key: str, where: str, voice: bool) -> float:
        seconds = self._number(entry, key, where, default=0.0, low=0, high=MAX_EDGE_S)
        if seconds and not voice:
            raise self.fail(f"{where}.{key}", "needs the shot's voice, and voice is off")
        if seconds > WARN_EDGE_S:
            LOG.warning(
                "%s: %s %g s is long; J and L cuts are usually 0.1 to 0.5 s", where, key, seconds
            )
        return seconds

    def _check_edges(self, shots: list[ReelShot]) -> None:
        if shots[0].audio_lead_s:
            raise self.fail("shots[0].audio_lead_s", "the first shot has nothing before it")
        if shots[-1].audio_tail_s:
            last = len(shots) - 1
            raise self.fail(f"shots[{last}].audio_tail_s", "the last shot has nothing after it")
        for index in range(1, len(shots)):
            before, after = shots[index - 1], shots[index]
            if before.audio_tail_s and after.audio_lead_s:
                raise self.fail(
                    f"shots[{index - 1}].audio_tail_s and shots[{index}].audio_lead_s",
                    f"the joint between {before.shot_id!r} and {after.shot_id!r} has a tail "
                    f"({before.audio_tail_s:g} s) and a lead ({after.audio_lead_s:g} s), which "
                    "patch two voices over each other; keep one of them",
                )

    def _beds(self, value: object) -> tuple[ReelBed, ...]:
        if not isinstance(value, list):
            raise self.fail("beds", f"must be a list, got {value!r}")
        beds = []
        for index, raw in enumerate(value):
            where = f"beds[{index}]"
            entry = self._object(raw, where, _BED)
            start = self._number(entry, "from_s", where, low=0)
            beds.append(
                ReelBed(
                    self._file(self._text(entry, "file", where)),
                    self._number(entry, "in_s", where, default=0.0, low=0),
                    start,
                    self._number(entry, "to_s", where, above=start),
                    self._number(entry, "gain_db", where, default=0.0, low=-60, high=24),
                )
            )
        return tuple(beds)

    def _texts(self, root: Mapping[str, Any]) -> tuple[ReelText, ...]:
        try:
            sheet = StyleSheet.load()
        except StyleError as error:
            raise self.fail("titles", str(error)) from error
        found = [
            *self._text_list(root.get("titles", []), "titles", _TITLE, DEFAULT_TITLE_STYLE, sheet),
            *self._text_list(root.get("labels", []), "labels", _LABEL, DEFAULT_LABEL_STYLE, sheet),
        ]
        return tuple(sorted(found, key=lambda each: each.start_s))

    def _text_list(
        self, value: object, key: str, allowed: set[str], default: str, sheet: StyleSheet
    ) -> list[ReelText]:
        if not isinstance(value, list):
            raise self.fail(key, f"must be a list, got {value!r}")
        found = []
        for index, raw in enumerate(value):
            where = f"{key}[{index}]"
            entry = self._object(raw, where, allowed)
            start = self._number(entry, "start_s", where, low=0)
            text = self._text(entry, "text", where)
            if "{" in text or "}" in text:
                raise self.fail(f"{where}.text", f"must not hold braces, got {text!r}")
            style = entry.get("style", default)
            if not isinstance(style, str) or style not in sheet.styles:
                raise self.fail(
                    f"{where}.style",
                    f"must be one of {', '.join(sorted(sheet.styles))}, got {style!r}",
                )
            found.append(
                ReelText(
                    start,
                    self._number(entry, "end_s", where, above=start),
                    text,
                    style,
                    self._position(entry.get("position"), f"{where}.position", sheet),
                    self._number(
                        entry, "tilt_deg", where, default=0.0, low=-MAX_TILT_DEG, high=MAX_TILT_DEG
                    ),
                )
            )
        return found

    def _position(self, value: object, where: str, sheet: StyleSheet) -> tuple[float, float] | None:
        if value is None:
            return None
        x, y = (float(n) for n in self._pair(value, where, "[x, y] as fractions of the frame"))
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise self.fail(where, f"fractions must lie in 0..1, got {value!r}")
        zone = sheet.safe_zones.get(TOP_ZONE)
        if zone is not None and y * sheet.play_res[1] < zone.margin_v:
            raise self.fail(
                where,
                f"y {y:g} is above the top safe zone, which ends at "
                f"{zone.margin_v / sheet.play_res[1]:.3f} of the frame height; the interface of "
                "the app covers it",
            )
        return x, y

    def _captions(self, value: object) -> Captions | None:
        if value is None:
            return None
        entry = self._object(value, "captions", _CAPTIONS)
        fonts = entry.get("fonts_dir")
        if fonts is not None and (not isinstance(fonts, str) or not fonts):
            raise self.fail("captions.fonts_dir", f"must be a folder name, got {fonts!r}")
        return Captions(
            self._file(self._text(entry, "file", "captions")),
            None if fonts is None else self._file(fonts),
        )


def is_reel_file(path: Path) -> bool:
    """Whether `path` holds a reel edit; a file that cannot be read as JSON is left to the
    reader the caller falls back to, which names the problem."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(document, dict) and document.get("schema") == SCHEMA


def load_reel(path: Path, catalogue: Catalogue | None = None) -> ReelEdit:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ManifestError(f"reel edit not found: {path}") from error
    except (OSError, ValueError) as error:
        raise ManifestError(f"reel edit {path} cannot be read: {error}") from error
    edit = _Reader(path, catalogue or Catalogue.load()).read(document)
    LOG.info(
        "reel edit %s: %d shot(s), %d bed run(s), voice chain %s",
        path.name,
        len(edit.shots),
        len(edit.beds),
        edit.voice_chain,
    )
    return edit


class ReelPlanner:
    """Lays a reel edit out as a render plan; `prober` reads the files. `with_captions` False
    leaves the caption file unread, for the commands that write it."""

    def __init__(
        self, prober: Prober, cut_fade_s: float = REEL_CUT_FADE_S, with_captions: bool = True
    ) -> None:
        self._prober = prober
        self._cut_fade_s = cut_fade_s
        self._with_captions = with_captions

    def plan(self, edit: ReelEdit) -> RenderPlan:
        grid = whole_rate(edit.fps)
        manifest = self._manifest(edit, grid)
        planner = Planner(
            self._prober, selections=self._selections(edit), cut_fade_s=self._cut_fade_s
        )
        plan = planner.plan(manifest)
        by_id = {shot.shot_id: shot for shot in edit.shots}
        pieces = tuple(self._finished(piece, by_id[piece.shot_id], grid) for piece in plan.pieces)
        pieces = self._with_edges(pieces, by_id, grid)
        pieces = self._with_end_fades(pieces, by_id, edit.phrase_end_fade_ms, grid)
        if edit.fade_out_s > plan.seconds:
            raise PlanError(
                f"reel edit {edit.path}: fade_out_s {edit.fade_out_s:g} is longer than the "
                f"reel, {plan.seconds:.2f} s"
            )
        return replace(
            plan,
            manifest_id=edit.path.stem,
            pieces=pieces,
            cut_sound=self._edge_spans(pieces),
            parts=self._beds(edit, plan, grid),
            voice_filters=voice_filters(edit.voice_chain),
            captions=self._captions(edit) if self._with_captions else None,
            titles=self._titles(edit, plan.seconds) if self._with_captions else None,
            fade_out_s=edit.fade_out_s,
            loudness_lufs=edit.lufs,
            loudnorm=Loudness(edit.lufs, edit.true_peak),
        )

    @staticmethod
    def _manifest(edit: ReelEdit, grid: int) -> Manifest:
        shots = []
        for index, each in enumerate(edit.shots):
            first = seconds_to_frames(each.in_s, grid)
            # Frames become an out time on the grid, so they come back whole.
            out_s = each.out_s if each.frames is None else (first + each.frames) / grid
            assert out_s is not None
            shots.append(
                Shot(
                    shot_id=each.shot_id,
                    scene_id=SCENE,
                    order=index,
                    index=index,
                    origin="footage",
                    status="ok",
                    planned_s=max(0.0, out_s - each.in_s),
                    file=edit.sources[each.source],
                    source_frames=None,
                    source_seconds=(each.in_s, out_s),
                    transition_in="cut",
                    audio_content="speech_lipsync" if each.voice else "none",
                    audio_stated=True,
                    criticality="must",
                    fallback="black",
                    insert_over=None,
                    at_s=0.0,
                    insert_sound="under",
                    graded=False,
                )
            )
        project = Project(
            name=edit.path.stem,
            fps=edit.fps,
            width=edit.width,
            height=edit.height,
            audio_rate=AUDIO_RATE,
            fit="fill",
            take_sound="all",
            gap_policy="black",
            loudness_lufs=edit.lufs,
            look=None,
        )
        return Manifest(edit.path.stem, edit.path, project, tuple(shots), (), ())

    @staticmethod
    def _selections(edit: ReelEdit) -> Selections:
        shots: dict[str, tuple[AppliedEffect, ...]] = {}
        joints: dict[tuple[str, str], AppliedEffect] = {}
        for index, each in enumerate(edit.shots):
            if each.effect is None:
                continue
            if each.effect.effect.kind == "transition":
                joints[(edit.shots[index - 1].shot_id, each.shot_id)] = each.effect
            else:
                shots[each.shot_id] = (each.effect,)
        return Selections(shots, joints)

    @staticmethod
    def _finished(piece: Piece, shot: ReelShot, grid: int) -> Piece:
        """The piece with its punch-in, once the file is known to hold its window and the sound
        asked for; a window past the end would freeze on the last frame."""
        facts = piece.source
        assert facts is not None
        ends = piece.seek_s + piece.frames / grid
        if facts.duration_s is not None and ends > facts.duration_s + 1 / grid:
            raise PlanError(
                f"shot {shot.shot_id}: its window ends at {ends:.3f} s "
                f"but {facts.path.name} lasts {facts.duration_s:.3f} s"
            )
        if shot.voice and piece.sound != "own":
            raise PlanError(f"shot {shot.shot_id}: voice is on but {facts.path.name} has no sound")
        punch = Punch(shot.zoom, *shot.centre) if shot.zoom != 1.0 else None
        return replace(piece, punch=punch)

    @staticmethod
    def _with_edges(
        pieces: tuple[Piece, ...], by_id: Mapping[str, ReelShot], grid: int
    ) -> tuple[Piece, ...]:
        """The pieces with their J and L lengths in frames, once the neighbours and the files are
        known to hold them."""
        found = []
        for index, piece in enumerate(pieces):
            shot = by_id[piece.shot_id]
            lead = seconds_to_frames(shot.audio_lead_s, grid)
            tail = seconds_to_frames(shot.audio_tail_s, grid)
            facts = piece.source
            assert facts is not None
            if lead:
                before = pieces[index - 1]
                if lead > before.frames:
                    raise PlanError(
                        f"shot {shot.shot_id}: audio_lead_s {shot.audio_lead_s:g} is longer "
                        f"than shot {before.shot_id}"
                    )
                if piece.seek_s - lead / grid < -1 / grid:
                    raise PlanError(
                        f"shot {shot.shot_id}: audio_lead_s {shot.audio_lead_s:g} reads the "
                        f"source from {piece.seek_s - lead / grid:.3f} s, before its start"
                    )
            if tail:
                after = pieces[index + 1]
                ends = piece.seek_s + (piece.frames + tail) / grid
                if tail > after.frames:
                    raise PlanError(
                        f"shot {shot.shot_id}: audio_tail_s {shot.audio_tail_s:g} is longer "
                        f"than shot {after.shot_id}"
                    )
                if facts.duration_s is not None and ends > facts.duration_s + 1 / grid:
                    raise PlanError(
                        f"shot {shot.shot_id}: audio_tail_s {shot.audio_tail_s:g} reads the "
                        f"source to {ends:.3f} s but {facts.path.name} lasts "
                        f"{facts.duration_s:.3f} s"
                    )
            found.append(replace(piece, audio_lead=lead, audio_tail=tail))
        ReelPlanner._warn_silenced(found, grid)
        return tuple(found)

    @staticmethod
    def _with_end_fades(
        pieces: tuple[Piece, ...], by_id: Mapping[str, ReelShot], phrase_ms: float, grid: int
    ) -> tuple[Piece, ...]:
        """The pieces with the longer fade on the sound at the end of a phrase; a shot's own
        `fade_out_ms` wins, and a mid-sentence jump keeps the cut fade."""
        found = []
        for index, piece in enumerate(pieces):
            shot = by_id[piece.shot_id]
            after = pieces[index + 1] if index + 1 < len(pieces) else None
            ms = shot.fade_out_ms
            if ms is None and cut_kind(piece, after, float(grid)) == PHRASE_END:
                ms = phrase_ms
            voiced = piece.sound == "own"
            found.append(replace(piece, end_fade_s=ms / 1000 if ms and voiced else 0.0))
        return tuple(found)

    @staticmethod
    def _warn_silenced(pieces: list[Piece], grid: int) -> None:
        """A tail or a lead mutes the neighbour's own sound under it; when that neighbour has
        voice, words may be lost, and only a words file can say which."""
        for index, piece in enumerate(pieces):
            if piece.audio_tail and pieces[index + 1].sound == "own":
                after = pieces[index + 1]
                LOG.warning(
                    "shot %s: audio_tail_s silences the first %.2f s of shot %s, which has voice; "
                    "`captions cards --reel` names the words lost there",
                    piece.shot_id,
                    piece.audio_tail / grid,
                    after.shot_id,
                )
            if piece.audio_lead and pieces[index - 1].sound == "own":
                LOG.warning(
                    "shot %s: audio_lead_s silences the last %.2f s of shot %s, which has voice; "
                    "`captions cards --reel` names the words lost there",
                    piece.shot_id,
                    piece.audio_lead / grid,
                    pieces[index - 1].shot_id,
                )

    @staticmethod
    def _edge_spans(pieces: tuple[Piece, ...]) -> tuple[Span, ...]:
        """Where the main line's own sound steps aside for a J or L voice: the end of the piece
        before a J cut and the start of the piece after an L cut."""
        spans = []
        for piece in pieces:
            if piece.audio_lead:
                spans.append(Span(piece.start - piece.audio_lead, piece.start))
            if piece.audio_tail:
                spans.append(Span(piece.end, piece.end + piece.audio_tail))
        return tuple(sorted(spans, key=lambda span: span.start))

    def _beds(self, edit: ReelEdit, plan: RenderPlan, grid: int) -> tuple[AudioPart, ...]:
        parts = []
        for number, bed in enumerate(edit.beds, 1):
            where = f"bed {number} ({bed.file.name})"
            try:
                facts = self._prober.probe(bed.file)
            except ProbeError as error:
                raise PlanError(f"{where}: {error}") from error
            if not facts.has_audio or facts.duration_s is None:
                raise PlanError(f"{where}: the file has no sound")
            start, end = seconds_to_frames(bed.from_s, grid), seconds_to_frames(bed.to_s, grid)
            if end > plan.length:
                raise PlanError(
                    f"{where}: runs to {bed.to_s:g} s but the reel ends at {plan.seconds:.2f} s"
                )
            needs = bed.in_s + (end - start) / grid
            if needs > facts.duration_s + 1 / grid:
                raise PlanError(
                    f"{where}: needs the file up to {needs:.2f} s, it lasts "
                    f"{facts.duration_s:.2f} s"
                )
            parts.append(
                AudioPart(
                    f"bed{number}", facts, start, bed.in_s, end - start, bed.gain_db, (), BED_FADE_S
                )
            )
        return tuple(sorted(parts, key=lambda part: part.start))

    @staticmethod
    def _captions(edit: ReelEdit) -> Captions | None:
        found = edit.captions
        if found is None:
            return None
        if not found.file.is_file():
            raise PlanError(f"reel edit {edit.path}: captions.file is not there: {found.file}")
        if found.file.suffix.lower() != ".ass":
            raise PlanError(
                f"reel edit {edit.path}: captions.file must be an .ass file, got {found.file.name}"
            )
        fonts_dir = FONTS_DIR if found.fonts_dir is None else found.fonts_dir
        if not fonts_dir.is_dir():
            raise PlanError(
                f"reel edit {edit.path}: captions.fonts_dir is not a folder: {fonts_dir}"
            )
        text = found.file.read_text(encoding="utf-8-sig")
        problems = FontFolder(fonts_dir).check(text)
        if problems:
            raise PlanError(f"reel edit {edit.path}: captions: " + "; ".join(problems))
        return replace(found, fonts_dir=fonts_dir)

    @staticmethod
    def _titles(edit: ReelEdit, seconds: float) -> Captions | None:
        """The titles and labels as an ASS file the reel's own text generates, burned after the
        captions; the reel edit stays the only place they are written."""
        if not edit.texts:
            return None
        late = [each for each in edit.texts if each.end_s > seconds + 1e-6]
        if late:
            raise PlanError(
                f"reel edit {edit.path}: {late[0].text!r} ends at {late[0].end_s:g} s but the "
                f"reel ends at {seconds:.2f} s"
            )
        # The styles are the shipped ones, so their faces are the shipped fonts.
        fonts_dir = FONTS_DIR
        sheet = StyleSheet.load()
        text = TitleWriter(sheet).write(edit.texts)
        problems = FontFolder(fonts_dir).check(text)
        if problems:
            raise PlanError(f"reel edit {edit.path}: titles: " + "; ".join(problems))
        folder = Path(tempfile.mkdtemp(prefix="ffkit-titles-"))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        written = folder / f"{edit.path.stem}_titles.ass"
        written.write_text(text, encoding="utf-8")
        return Captions(written, fonts_dir)


class TitleWriter:
    """Turns reel titles and labels into the text of one ASS file, one event for each."""

    def __init__(self, sheet: StyleSheet) -> None:
        self._sheet = sheet

    def write(self, texts: tuple[ReelText, ...]) -> str:
        writer = AssWriter(self._sheet)
        width, height = self._sheet.play_res
        for each in texts:
            tags = ""
            if each.position is not None:
                tags += f"\\pos({each.position[0] * width:.0f},{each.position[1] * height:.0f})"
            if each.tilt_deg:
                tags += f"\\frz{each.tilt_deg:g}"
            shown = (
                each.text.upper() if self._sheet.get(each.style).text_case == "upper" else each.text
            )
            shown = shown.replace("\n", "\\N")
            writer.add(
                each.start_s, each.end_s, each.style, ("{" + tags + "}" if tags else "") + shown
            )
        return writer.render()
