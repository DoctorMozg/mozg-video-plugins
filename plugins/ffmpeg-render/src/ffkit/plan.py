"""Reads a manifest into a render plan: what each stretch of the film shows and which sounds play
where, with the facts of every file already probed, so that compiling the plan needs no disk."""

from __future__ import annotations

import hashlib
import logging
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Literal, NamedTuple

from ffkit.effects import AppliedEffect, Catalogue, Joint, Selections, peak_head
from ffkit.errors import PlanError, ProbeError
from ffkit.footage import footage_in_seconds
from ffkit.grade import ALL_SHOTS, Grade
from ffkit.layout import (
    Layout,
    Span,
    duck_windows,
    lowering_inserts,
    own_sound_muted,
    plan_layout,
    stated_range,
)
from ffkit.manifest import Fit, InsertSound, Manifest, Shot, Stem
from ffkit.probe import MediaFacts, Prober
from ffkit.reframe_path import ALL_SHOTS as ALL_REFRAMED
from ffkit.reframe_path import Reframe
from ffkit.texture import Texture
from ffkit.timecode import exact_rate, whole_rate
from ffkit.titles import DEFAULT_FONT, TextLine, title_lines
from ffkit.voice import stem_filters

LOG = logging.getLogger(__name__)

# A cut is faded over this long on the sound of a take (a heuristic: 10 to 30 ms hides a click).
CUT_FADE_S = 0.015
# The manifest gives a dissolve no length; the Resolve route lays half a second.
DISSOLVE_ID = "dissolve"
DISSOLVE_S = 0.5
# Frames a still can lend to a transition: it has no end.
ENDLESS = 10**6

PieceKind = Literal["take", "still", "black", "title"]
# The sound of a piece: its file's own, switched off by the take-sound rule, or none to play.
PieceSound = Literal["own", "muted", "none"]


class UnusableVoice(PlanError):
    """A declared voice that cannot be laid on the timeline."""


@dataclass(frozen=True)
class Punch:
    """A punch-in: the picture is cropped to 1/`zoom` of its size, centred on the point
    (`cx`, `cy`) given as fractions of the frame and held inside it."""

    zoom: float
    cx: float
    cy: float


@dataclass(frozen=True)
class Captions:
    """An ASS file burned over the finished picture with libass."""

    file: Path
    fonts_dir: Path | None = None


@dataclass(frozen=True)
class LoudnessFit:
    """The gain and the limiter ceiling that put the encoded review file on its target, found by
    trial encodes of the mix; `lufs` and `peak` are what the last trial measured."""

    gain_db: float
    ceiling_db: float
    lufs: float
    peak: float


@dataclass(frozen=True)
class Loudness:
    """The loudness the sound is normalised to; `fit` comes from a first pass over the mix, and
    without it the graph only hands the mix out to be measured."""

    lufs: float
    true_peak: float
    fit: LoudnessFit | None = None


@dataclass(frozen=True)
class Piece:
    """A stretch of the film: `frames` from timeline frame `start`. A take is read from `seek_s`
    into its file; `freeze` shows that one frame for the whole stretch (a hold)."""

    shot_id: str
    start: int
    frames: int
    kind: PieceKind
    source: MediaFacts | None = None
    seek_s: float = 0.0
    freeze: bool = False
    lines: tuple[TextLine, ...] = ()
    grade: Grade | None = None
    sound: PieceSound = "none"
    # Decibels added to the own sound of the take.
    sound_gain_db: float = 0.0
    effects: tuple[AppliedEffect, ...] = ()
    # The transition from the piece before, centred on the cut between them.
    joint: Joint | None = None
    scene_id: str = ""
    # The crop that follows the subject in a take, laid before the fit to the timeline's size.
    reframe: Reframe | None = None
    punch: Punch | None = None
    # Frames of the piece's own sound that play before its picture (J cut) and after it (L cut).
    audio_lead: int = 0
    audio_tail: int = 0
    # Seconds of fade on the end of the own sound at a hard cut; 0 takes the plan's cut fade.
    end_fade_s: float = 0.0

    @property
    def end(self) -> int:
        return self.start + self.frames

    @property
    def retimed(self) -> bool:
        return any(each.retime for each in self.effects)


@dataclass(frozen=True)
class Overlay:
    """An insert laid over the main line; `sound` is what it does to the sound."""

    piece: Piece
    sound: InsertSound
    # Where the insert's own sound plays, which an own insert on top takes from one below.
    audible: tuple[Span, ...]


@dataclass(frozen=True)
class AudioPart:
    """A stem, or one run of a bed, on the timeline: `frames` from `start`, read from `seek_s`
    into its file, `gain_db` louder and dipping in the `dips` windows."""

    part_id: str
    source: MediaFacts
    start: int
    seek_s: float
    frames: int
    gain_db: float
    dips: tuple[Span, ...]
    # Fade at both ends of the run, so that a bed cut mid-song does not click.
    fade_s: float = 0.0
    # The run carries speech (a voice stem).
    voice: bool = False
    # Filters of the stem's named preset, laid on the file before anything else.
    filters: tuple[str, ...] = ()
    # The loudness the stem is brought to by a gain measured on `trim_s` to `trim_s + span_s` of
    # its file (to the end when span_s is None), filtered; the renderer turns it into gain_db.
    target_lufs: float | None = None
    trim_s: float = 0.0
    span_s: float | None = None
    # Fades at the ends of the run, ahead of the fade of a bed (`fade_s`).
    fade_in_s: float = 0.0
    fade_out_s: float = 0.0
    # A looped stem repeats `loop_s` seconds of its file, read from `seek_s`; the run starts
    # `into_s` seconds into that endless sound.
    loop_s: float = 0.0
    into_s: float = 0.0


class LaidParts(NamedTuple):
    parts: list[AudioPart]
    cut_voice: tuple[tuple[str, float], ...]
    short_stems: tuple[tuple[str, float, float], ...]
    music_tail: tuple[float, float] | None


@dataclass(frozen=True)
class RenderPlan:
    manifest_id: str
    width: int
    height: int
    rate: Fraction
    grid: int
    audio_rate: int
    fit: Fit
    font: Path
    pieces: tuple[Piece, ...]
    overlays: tuple[Overlay, ...]
    parts: tuple[AudioPart, ...]
    # Where the sound of the main line is cut because an own insert plays its own there.
    cut_sound: tuple[Span, ...]
    loudness_lufs: float | None = None
    # The fade out and in of the own sound of takes at a hard cut; 0 leaves the cuts bare.
    cut_fade_s: float = CUT_FADE_S
    # Laid over the whole film after its inserts, beside the grades of single clips.
    texture: Texture | None = None
    # Filters laid on the own sound of every take, ahead of the fades at the cuts.
    voice_filters: tuple[str, ...] = ()
    captions: Captions | None = None
    # Titles and labels of a reel edit, burned over the picture after the captions.
    titles: Captions | None = None
    fade_out_s: float = 0.0
    loudnorm: Loudness | None = None
    # Text cues of the manifest that no title card shows; only a graphics file can lay them.
    undrawn_text: int = 0
    # Voice stems whose end the end of the pictures cuts: the stem id and the seconds lost.
    cut_voice: tuple[tuple[str, float], ...] = ()
    # Stems without `loop` that ask for more than their file holds after trim_from_s:
    # (stem id, seconds asked, seconds held).
    short_stems: tuple[tuple[str, float, float], ...] = ()
    # Where the last music stem stops and the seconds of film left after it; None without music.
    music_tail: tuple[float, float] | None = None
    checked_inputs: int = 0
    unchecked_inputs: int = 0
    input_digests: Mapping[Path, str] = field(default_factory=dict)

    @property
    def length(self) -> int:
        return self.pieces[-1].end

    @property
    def needs_font(self) -> bool:
        return any(piece.kind == "title" for piece in self.pieces)

    @property
    def seconds(self) -> float:
        return float(self.length / self.rate)

    @property
    def effects_used(self) -> list[AppliedEffect]:
        found = [each for piece in self.pieces for each in piece.effects]
        found += [piece.joint.applied for piece in self.pieces if piece.joint is not None]
        found += [each for over in self.overlays for each in over.piece.effects]
        return found

    @property
    def hdr_sources(self) -> list[Path]:
        """The files of the film whose picture is HLG or PQ, which the render tone-maps."""
        pieces = [*self.pieces, *(over.piece for over in self.overlays)]
        return sorted({p.source.path for p in pieces if p.source is not None and p.source.is_hdr})

    def sample(self, frame: int) -> int:
        """The sample a frame starts on; pieces cut on these add up to the film to the sample."""
        return round(frame * self.audio_rate / self.rate)


def _remaining(span: Span, cuts: list[Span]) -> tuple[Span, ...]:
    kept: list[Span] = []
    cursor = span.start
    for cut in sorted(cuts, key=lambda each: each.start):
        if cut.end <= cursor or cut.start >= span.end:
            continue
        if cut.start > cursor:
            kept.append(Span(cursor, cut.start))
        cursor = max(cursor, cut.end)
    if cursor < span.end:
        kept.append(Span(cursor, span.end))
    return tuple(kept)


class Planner:
    """Lays a manifest out as a plan; `prober` reads the files, `grades` maps a shot id (or `*`)
    to the grade laid on its clip, and `texture` is laid over the whole film."""

    def __init__(
        self,
        prober: Prober,
        grades: Mapping[str, Grade] | None = None,
        font: Path = DEFAULT_FONT,
        selections: Selections | None = None,
        catalogue: Catalogue | None = None,
        cut_fade_s: float = CUT_FADE_S,
        texture: Texture | None = None,
        reframes: Mapping[str, Reframe] | None = None,
        take_gains: Mapping[str, float] | None = None,
    ) -> None:
        if cut_fade_s < 0:
            raise PlanError(f"the cut fade cannot be negative, got {cut_fade_s}")
        self._selections = selections or Selections()
        self._catalogue = catalogue
        self._cut_fade_s = cut_fade_s
        self._prober = prober
        self._texture = texture
        self._grades = dict(grades or {})
        self._reframes = dict(reframes or {})
        self._take_gains = dict(take_gains or {})
        self._font = font
        self._facts: dict[Path, MediaFacts] = {}
        self._digests: dict[Path, str] = {}
        self._hashless: set[Path] = set()
        self._checked: set[Path] = set()

    def plan(
        self, manifest: Manifest, *, known_digests: Mapping[Path, str] | None = None
    ) -> RenderPlan:
        self._facts.clear()
        self._digests = dict(known_digests or {})
        self._hashless.clear()
        self._checked.clear()
        unknown = sorted(set(self._take_gains) - {shot.shot_id for shot in manifest.shots})
        if unknown:
            raise PlanError(
                f"the take-gain file names shots the manifest lacks: {', '.join(unknown)}"
            )
        manifest = footage_in_seconds(manifest, self._probe_shot)
        manifest = self._voices_of_silent_takes(manifest)
        project = manifest.project
        grid = whole_rate(project.fps)
        layout = plan_layout(manifest, grid)
        if layout.length == 0:
            raise PlanError("the manifest has no shot on its main line, so there is no film")
        size = (project.width, project.height)
        shots = {shot.shot_id: shot for shot in manifest.shots}
        pieces = self._main_line(manifest, layout, size)
        overlays = self._overlays(manifest, layout, shots)
        pieces, overlays = self._lay_effects(manifest, pieces, overlays)
        laid_parts = self._parts(manifest, layout)
        parts = laid_parts.parts
        cut_spans = tuple(
            layout.inserts[each.piece.shot_id] for each in overlays if each.sound == "own"
        )
        LOG.info(
            "plan: %d piece(s), %d overlay(s), %d sound part(s), %d frames at %s fps",
            len(pieces),
            len(overlays),
            len(parts),
            layout.length,
            exact_rate(project.fps),
        )
        return RenderPlan(
            manifest_id=manifest.manifest_id,
            width=project.width,
            height=project.height,
            rate=exact_rate(project.fps),
            grid=grid,
            audio_rate=project.audio_rate,
            fit=project.fit,
            font=self._font,
            pieces=tuple(pieces),
            overlays=tuple(overlays),
            parts=tuple(parts),
            cut_sound=cut_spans,
            loudness_lufs=project.loudness_lufs,
            cut_fade_s=self._cut_fade_s,
            texture=self._texture or None,
            undrawn_text=manifest.text_cues - _carded(manifest, pieces),
            cut_voice=laid_parts.cut_voice,
            short_stems=laid_parts.short_stems,
            music_tail=laid_parts.music_tail,
            checked_inputs=len(self._checked),
            unchecked_inputs=len(self._hashless - self._checked),
            input_digests={path: self._digests[path] for path in self._checked},
        )

    def _voices_of_silent_takes(self, manifest: Manifest) -> Manifest:
        """Mix the voice stem when its take could not carry the voice into the edit."""
        files = {shot.shot_id: shot.file for shot in manifest.shots if shot.usable}
        stems = []
        for stem in manifest.stems:
            file = files.get(stem.shot_id) if stem.lip_sync and stem.shot_id else None
            if stem.lip_sync and (
                file is None or not self._probe(file, f"shot {stem.shot_id}").has_audio
            ):
                LOG.warning(
                    "stem %s is lip_sync but shot %s has no usable take sound, so it is mixed",
                    stem.stem_id,
                    stem.shot_id,
                )
                stem = replace(stem, lip_sync=False)
            stems.append(stem)
        return replace(manifest, stems=tuple(stems))

    def _probe_shot(self, shot: Shot) -> MediaFacts:
        assert shot.file is not None
        return self._probe(shot.file, f"shot {shot.shot_id}")

    def _probe(self, path: Path, owner: str) -> MediaFacts:
        if path not in self._facts:
            try:
                self._facts[path] = self._prober.probe(path)
            except ProbeError as error:
                raise PlanError(f"{owner}: {error}") from error
        return self._facts[path]

    def _check_bound_file(self, path: Path, owner: str, expected: str | None) -> None:
        try:
            resolved = path.resolve()
            if expected is None:
                self._hashless.add(resolved)
                return
            if resolved not in self._digests:
                with resolved.open("rb") as source:
                    self._digests[resolved] = hashlib.file_digest(source, "sha256").hexdigest()
        except OSError as error:
            raise PlanError(f"hash_unreadable: {owner}: cannot hash {path}: {error}") from error
        if self._digests[resolved] != expected:
            raise PlanError(
                f"hash_mismatch: {owner}: {path} changed since binding; rebind the manifest"
            )
        self._checked.add(resolved)

    def _grade_for(self, manifest: Manifest, shot: Shot) -> Grade | None:
        own = self._grades.get(shot.shot_id) or self._grades.get(ALL_SHOTS)
        if own is not None:
            return own
        look = manifest.project.look
        if look is None or shot.graded:
            return None
        if look.kind != "lut":
            LOG.warning("series look %s is a DaVinci still, which ffkit cannot apply", look.file)
            return None
        return Grade(cubes=(look.file,))

    def _picture(self, manifest: Manifest, shot: Shot, span: Span, fps: int) -> Piece:
        """A piece that shows the file of a usable shot over `span`."""
        assert shot.file is not None
        facts = self._probe(shot.file, f"shot {shot.shot_id}")
        if not facts.has_video:
            raise PlanError(f"shot {shot.shot_id}: {shot.file} holds no picture")
        self._check_bound_file(shot.file, f"shot {shot.shot_id}", shot.sha256)
        stated = stated_range(shot, fps)
        seek = 0.0 if stated is None else stated[0] / fps
        image = facts.is_image or shot.origin == "still"
        if not image and facts.duration_s is not None and seek >= facts.duration_s:
            raise PlanError(
                f"shot {shot.shot_id}: its window starts at {seek:.3f} s but {shot.file.name} "
                f"lasts {facts.duration_s:.3f} s"
            )
        sound: PieceSound = "none"
        if facts.has_audio and not image:
            muted = (not shot.is_insert) and own_sound_muted(shot, manifest.project.take_sound)
            sound = "muted" if muted else "own"
        return Piece(
            shot.shot_id,
            span.start,
            span.frames,
            "still" if image else "take",
            source=facts,
            seek_s=seek,
            grade=self._grade_for(manifest, shot),
            sound=sound,
            sound_gain_db=self._take_gains.get(shot.shot_id, 0.0),
            scene_id=shot.scene_id,
            reframe=None if image else self._reframe_for(shot, facts),
        )

    def _reframe_for(self, shot: Shot, facts: MediaFacts) -> Reframe | None:
        reframe = self._reframes.get(shot.shot_id) or self._reframes.get(ALL_REFRAMED)
        size = None if reframe is None else reframe.source_size
        # Rotation is not in the facts, so a portrait file may be stored as landscape.
        if size is not None and sorted(size) != sorted((facts.width or 0, facts.height or 0)):
            raise PlanError(
                f"shot {shot.shot_id}: its crop path was made for a {size[0]}x{size[1]} "
                f"picture but {facts.path.name} is {facts.width}x{facts.height}"
            )
        return reframe

    @staticmethod
    def _has_end_card(manifest: Manifest, shot: Shot) -> bool:
        return any(
            cue.kind == "end_card" and cue.shot_id == shot.shot_id for cue in manifest.ad_cues
        )

    def _card_text(self, manifest: Manifest, shot: Shot) -> str | None:
        cues = sorted(
            (cue for cue in manifest.titles if cue.shot_id == shot.shot_id),
            key=lambda cue: (cue.start_s, cue.index),
        )
        return "\n".join(cue.text for cue in cues) if cues else None

    def _gap(
        self,
        manifest: Manifest,
        shot: Shot,
        span: Span,
        size: tuple[int, int],
        last_shown: tuple[Piece, int] | None,
    ) -> Piece:
        """What stands in for a shot without a picture: a held frame, a title card, or black."""
        if shot.criticality == "must" and shot.origin != "title":
            raise PlanError(
                f"shot {shot.shot_id} must be in the film and has no picture ({shot.status})"
            )
        wanted = "title" if shot.origin == "title" else shot.fallback
        if wanted == "title":
            text = self._card_text(manifest, shot)
            if (text is None or not text.strip()) and self._has_end_card(manifest, shot):
                # The end card is drawn over this black, so it is the shot's picture.
                return Piece(shot.shot_id, span.start, span.frames, "title", lines=())
            if text is None:
                raise PlanError(f"shot {shot.shot_id}: a title card needs a title cue on the shot")
            return Piece(
                shot.shot_id, span.start, span.frames, "title", lines=title_lines(text, size)
            )
        if wanted == "hold" and last_shown is not None:
            shown, until = last_shown
            assert shown.source is not None
            seek = shown.seek_s + (until - 1) / self._grid(manifest)
            last = shown.source.duration_s
            if last is not None and not shown.source.is_image:
                # A frame past the end of a take that runs short is its last one.
                seek = max(0.0, min(seek, last - 2 / self._grid(manifest)))
            LOG.info("shot %s holds the last frame of %s", shot.shot_id, shown.shot_id)
            return Piece(
                shot.shot_id,
                span.start,
                span.frames,
                "take",
                source=shown.source,
                seek_s=seek,
                freeze=True,
                grade=shown.grade,
            )
        LOG.warning("shot %s has no picture (%s): black stands in", shot.shot_id, shot.status)
        return Piece(shot.shot_id, span.start, span.frames, "black")

    @staticmethod
    def _grid(manifest: Manifest) -> int:
        return whole_rate(manifest.project.fps)

    def _main_line(self, manifest: Manifest, layout: Layout, size: tuple[int, int]) -> list[Piece]:
        pieces: list[Piece] = []
        last_shown: tuple[Piece, int] | None = None
        for shot in manifest.main_line:
            span = layout.shots.get(shot.shot_id)
            if span is None:
                continue
            if shot.usable:
                piece = self._picture(manifest, shot, span, layout.fps)
                stated = stated_range(shot, layout.fps)
                until = max(1, stated[1]) if stated is not None else span.frames
                # A held frame is counted from the start of the window of the shot it holds.
                last_shown = (piece, until - (stated[0] if stated else 0))
            else:
                piece = self._gap(manifest, shot, span, size, last_shown)
                if piece.kind == "title" or shot.criticality == "must" or shot.fallback != "hold":
                    last_shown = None
            pieces.append(piece)
        return pieces

    def _overlays(
        self, manifest: Manifest, layout: Layout, shots: Mapping[str, Shot]
    ) -> list[Overlay]:
        found: list[Overlay] = []
        owning = [
            (shot, layout.inserts[shot.shot_id])
            for shot in manifest.inserts
            if shot.shot_id in layout.inserts and shot.insert_sound == "own"
        ]
        for insert in manifest.inserts:
            span = layout.inserts.get(insert.shot_id)
            if span is None:
                continue
            piece = self._picture(manifest, shots[insert.shot_id], span, layout.fps)
            if insert.insert_sound in ("under",):
                audible: tuple[Span, ...] = ()
            elif insert.insert_sound == "own":
                above = [s for other, s in owning if other.order > insert.order]
                audible = _remaining(span, above)
            else:
                audible = (span,)
            if piece.sound == "none":
                audible = ()
            found.append(Overlay(piece, insert.insert_sound, audible))
        return found

    def _parts(self, manifest: Manifest, layout: Layout) -> LaidParts:
        fps = layout.fps
        cut_voice: list[tuple[str, float]] = []
        short_stems: list[tuple[str, float, float]] = []
        music_end = 0
        placed: dict[str, tuple[Stem, MediaFacts]] = {}
        laid = {}
        lefts: dict[str, float] = {}
        for stem in manifest.stems:
            if stem.kind == "native" or stem.lip_sync:
                continue
            voice = stem.kind == "voice"
            if stem.file is None or stem.status not in ("ok", "stale"):
                if voice:
                    raise UnusableVoice(
                        f"voice stem {stem.stem_id} has no usable file (status: {stem.status})"
                    )
                continue
            try:
                facts = self._probe(stem.file, f"stem {stem.stem_id}")
            except PlanError as error:
                if voice:
                    raise UnusableVoice(f"voice stem {stem.stem_id}: {error}") from error
                raise
            if not facts.has_audio or facts.duration_s is None:
                if voice:
                    raise UnusableVoice(
                        f"voice stem {stem.stem_id} has no audio of a known length in {stem.file}"
                    )
                LOG.warning("stem %s has no sound in %s: left out", stem.stem_id, stem.file)
                continue
            if stem.trim_from_s >= facts.duration_s:
                if voice:
                    raise UnusableVoice(
                        f"voice stem {stem.stem_id} starts at {stem.trim_from_s:.2f} s but "
                        f"{stem.file} ends at {facts.duration_s:.2f} s"
                    )
                LOG.warning(
                    "stem %s trims from %.2f s but %s is %.2f s long: left out",
                    stem.stem_id,
                    stem.trim_from_s,
                    stem.file,
                    facts.duration_s,
                )
                continue
            left = facts.duration_s - stem.trim_from_s
            lefts[stem.stem_id] = left
            pieces = layout.stem_pieces(stem, max(1, round(left * fps)))
            if voice and not pieces:
                raise UnusableVoice(f"voice stem {stem.stem_id} has no playable span in the film")
            lost = sum(piece.cut for piece in pieces)
            if stem.kind == "voice" and lost and not stem.loop:
                # Speech cut by the end of the film is heard as a broken line, unlike a bed.
                LOG.warning(
                    "voice stem %s runs %.2f s past the end of the pictures and is cut there",
                    stem.stem_id,
                    lost / fps,
                )
                cut_voice.append((stem.stem_id, lost / fps))
            asked = stem.duration_s
            if asked is not None and not stem.loop and asked > left + 1 / fps:
                LOG.warning("stem %s asks %.2f s, its file holds %.2f s", stem.stem_id, asked, left)
                short_stems.append((stem.stem_id, asked, left))
            if stem.kind == "music" and pieces:
                music_end = max(music_end, *(piece.end for piece in pieces))
            if pieces:
                self._check_bound_file(stem.file, f"stem {stem.stem_id}", stem.sha256)
                placed[stem.stem_id] = (stem, facts)
                laid[stem.stem_id] = pieces
        spans = {key: [Span(p.start, p.end) for p in pieces] for key, pieces in laid.items()}
        priorities = {stem.stem_id: stem.duck_priority for stem in manifest.stems}
        windows = duck_windows(priorities, spans, lowering_inserts(manifest, layout))
        parts: list[AudioPart] = []
        for key, pieces in laid.items():
            stem, facts = placed[key]
            for number, piece in enumerate(pieces, 1):
                span = Span(piece.start, piece.end)
                dips = tuple(w for w in windows.get(key, ()) if w.overlaps(span))
                read = piece.source_in / fps
                parts.append(
                    AudioPart(
                        f"{key}#{number}",
                        facts,
                        piece.start,
                        stem.trim_from_s if stem.loop else stem.trim_from_s + read,
                        piece.length,
                        stem.gain_db,
                        dips,
                        voice=stem.kind == "voice",
                        filters=stem_filters(stem.filter),
                        target_lufs=stem.target_lufs,
                        trim_s=stem.trim_from_s,
                        span_s=None if stem.loop else stem.duration_s,
                        fade_in_s=stem.fade_in_s,
                        fade_out_s=stem.fade_out_s,
                        loop_s=lefts[key] if stem.loop else 0.0,
                        into_s=read if stem.loop else 0.0,
                    )
                )
        tail = (music_end / fps, (layout.length - music_end) / fps) if music_end else None
        ordered = sorted(parts, key=lambda part: (part.start, part.part_id))
        return LaidParts(ordered, tuple(cut_voice), tuple(short_stems), tail)

    def _lay_effects(
        self, manifest: Manifest, pieces: list[Piece], overlays: list[Overlay]
    ) -> tuple[list[Piece], list[Overlay]]:
        """Shot effects from the side file, then the joints: the manifest's dissolves and the
        side file's transitions, each as long as the takes' handles allow."""
        main_ids = {piece.shot_id for piece in pieces}
        insert_ids = {over.piece.shot_id for over in overlays}
        for key in self._selections.shots:
            if key not in main_ids | insert_ids:
                raise PlanError(f"effects: shot {key!r} is not in the film")
        pairs = {(a.shot_id, b.shot_id) for a, b in pairwise(pieces)}
        for named in self._selections.joints:
            if named not in pairs:
                raise PlanError(
                    f"effects: joint {named[0]}>{named[1]} is not two neighbours on the main line"
                )
        laid = [
            replace(piece, effects=self._selections.shots.get(piece.shot_id, ()))
            for piece in pieces
        ]
        for index in range(1, len(laid)):
            wanted = self._wanted_joint(manifest, laid[index - 1], laid[index])
            if wanted is None:
                continue
            joint = self._fit_joint(manifest, laid, index, wanted)
            if joint is not None:
                laid[index] = replace(laid[index], joint=joint)
        spanned = []
        for over in overlays:
            uses = self._selections.shots.get(over.piece.shot_id, ())
            if any(each.effect.kind == "audio" for each in uses):
                raise PlanError(f"effects: insert {over.piece.shot_id} cannot carry a sound effect")
            spanned.append(replace(over, piece=replace(over.piece, effects=uses)))
        return laid, spanned

    def _wanted_joint(
        self, manifest: Manifest, before: Piece, piece: Piece
    ) -> AppliedEffect | None:
        named = self._selections.joints.get((before.shot_id, piece.shot_id))
        if named is not None:
            return named
        shot = next(each for each in manifest.shots if each.shot_id == piece.shot_id)
        if shot.transition_in != "dissolve":
            return None
        if self._catalogue is None:
            self._catalogue = Catalogue.load()
        return AppliedEffect(self._catalogue.get(DISSOLVE_ID, "dissolve"), {}, DISSOLVE_S)

    @staticmethod
    def _handles(piece: Piece, rate: Fraction) -> tuple[int, int] | None:
        """Whole frames the source holds before and after the piece's window, or None when
        the piece has no source frames to lend."""
        if piece.kind not in ("take", "still") or piece.source is None or piece.freeze:
            return None
        if piece.retimed:
            return None
        if piece.kind == "still":
            return ENDLESS, ENDLESS
        length = piece.source.duration_s
        if length is None:
            return None
        before = math.floor(piece.seek_s * float(rate) + 1e-6)
        after = math.floor((length - piece.seek_s) * float(rate) + 1e-6) - piece.frames
        return before, max(after, 0)

    def _fit_joint(
        self, manifest: Manifest, pieces: list[Piece], index: int, wanted: AppliedEffect
    ) -> Joint | None:
        """The joint into pieces[index], shortened to what both takes can give, or None (a cut)."""
        rate = exact_rate(manifest.project.fps)
        before, piece = pieces[index - 1], pieces[index]
        outgoing, incoming = self._handles(before, rate), self._handles(piece, rate)
        name = f"{before.shot_id}>{piece.shot_id}"
        if outgoing is None or incoming is None:
            LOG.warning("joint %s: a side has no source frames to lend, so it is a cut", name)
            return None
        spare = before.frames - (before.joint.tail if before.joint else 0)
        frames = max(2, round(wanted.duration_s * float(rate)))
        fitted = frames
        while fitted >= 2:
            head = peak_head(fitted, wanted.effect.peak_at)
            tail = fitted - head
            if head <= min(incoming[0], spare) and tail <= min(outgoing[1], piece.frames):
                break
            fitted -= 1
        else:
            LOG.warning("joint %s: the takes hold too few frames past their windows: a cut", name)
            return None
        if fitted < frames:
            LOG.warning(
                "joint %s is shortened from %d to %d frames by the handles", name, frames, fitted
            )
        return Joint(fitted, wanted)


def _carded(manifest: Manifest, pieces: Iterable[Piece]) -> int:
    """The title cues that a title card of the plan shows."""
    cards = {piece.shot_id for piece in pieces if piece.kind == "title"}
    return sum(1 for cue in manifest.titles if cue.shot_id in cards)
