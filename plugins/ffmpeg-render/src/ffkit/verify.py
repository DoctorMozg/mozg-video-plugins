"""Checks a rendered file against its plan: ffprobe streams, duration within a frame, loudness,
and black or frozen stretches that the plan does not account for."""

from __future__ import annotations

import json
import logging
import re
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Any

from ffkit.adgraphics import END_CARD_PAGE
from ffkit.compose import GraphicOverlay, start_of
from ffkit.errors import FfkitError
from ffkit.graphics import frame_count
from ffkit.manifest import LogoCue
from ffkit.mediarun import ToolError, run_tool
from ffkit.plan import Loudness, Piece, RenderPlan
from ffkit.probe import FfprobeProber, MediaFacts, Prober
from ffkit.sampling import FrameSampler
from ffkit.scopes import BRNG_WARN_PCT, ShotScope, measure_shot, scope_notices
from ffkit.templates import resolve_template

LOG = logging.getLogger(__name__)

ANALYSIS_TIMEOUT_S = 900.0
# A stretch counts as black below this picture level, and as still when frames differ less than
# this; both last at least this long. Heuristic values, UNTESTED against a person's eye.
BLACK_MIN_S = 0.1
BLACK_PIXEL_THRESHOLD = 0.10
FREEZE_NOISE = 0.001
FREEZE_MIN_S = 0.5
# A still picture with no voice for this long is what a viewer notices; shorter holds are pauses.
VOICELESS_FREEZE_MIN_S = 1.5
# An expected stretch may start or end this many frames off the plan's.
SLACK_FRAMES = 2
BT709 = "bt709"
# The loudness of a normalising plan may miss its target by this much before it is warned.
LOUDNESS_TOLERANCE_LU = 0.5
# AAC priming and padding stretch the container past the picture: 72 ms measured on one reel
# (3.4 frames of 1024 samples); four frames are allowed, the picture is still counted exactly.
AAC_FRAME_SAMPLES = 1024
AAC_SLACK_FRAMES = 4
# Frames of each shot that the scope checks look at.
SCOPE_FRAMES = 3
# UNTESTED beyond synthetic fixtures (flat colour 0, test pattern 188, soft gradient 15,
# 2026-11-21): no real film's first frame was measured against this limit.
POSTER_SOLID_MAX_RANGE = 8
# A wordmark 0.12 of a 1080 frame wide (130 px, letters about 12 px) read as a smudge in one film
# judged by eye on 2026-11-23 (n=1); the floor sits a little above it. UNTESTED beyond that film.
LOGO_MIN_SHORT_SIDE_SHARE = 0.15

_BLACK = re.compile(r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)")
_FREEZE_START = re.compile(r"freeze_start:\s*(?P<value>[\d.]+)")
_FREEZE_END = re.compile(r"freeze_end:\s*(?P<value>[\d.]+)")
_PROGRESS_FRAMES = re.compile(r"^frame=(?P<value>\d+)$", re.MULTILINE)
_INTEGRATED = re.compile(r"^\s*I:\s*(?P<value>-?[\d.]+|-inf)\s+LUFS", re.MULTILINE)
_PEAK = re.compile(r"^\s*Peak:\s*(?P<value>-?[\d.]+|-inf)\s+dBFS", re.MULTILINE)


class Level(Enum):
    ERROR = "error"
    WARN = "warn"
    INFO = "info"


@dataclass(frozen=True)
class Finding:
    level: Level
    code: str
    message: str
    data: dict[str, object] = field(default_factory=dict)


def _stretch_text(start: float, end: float) -> str:
    return f"{start:.2f} to {end:.2f} s"


def check_streams(facts: MediaFacts, plan: RenderPlan) -> list[Finding]:
    found: list[Finding] = []

    def wrong(code: str, message: str) -> None:
        found.append(Finding(Level.ERROR, code, message))

    if not facts.has_video:
        wrong("no_video", f"{facts.path.name} has no picture stream")
    else:
        if (facts.width, facts.height) != (plan.width, plan.height):
            wrong(
                "size",
                f"picture is {facts.width}x{facts.height}, the plan is {plan.width}x{plan.height}",
            )
        if facts.fps is None or abs(float(facts.fps - plan.rate)) > 1e-3:
            wrong("frame_rate", f"frame rate is {facts.fps}, the plan is {plan.rate}")
        tags = (facts.color_space, facts.color_primaries, facts.color_transfer)
        # A ProRes file cannot state its range; the format is limited range by definition.
        unstated_ok = facts.video_codec == "prores" and facts.color_range is None
        if tags != (BT709, BT709, BT709) or (facts.color_range != "tv" and not unstated_ok):
            wrong(
                "colour_tags",
                "colour tags are matrix/primaries/transfer/range "
                f"{facts.color_space}/{facts.color_primaries}/{facts.color_transfer}/"
                f"{facts.color_range}, expected bt709 and tv",
            )
    if not facts.has_audio:
        wrong("no_audio", f"{facts.path.name} has no sound stream")
    else:
        if facts.sample_rate != plan.audio_rate:
            wrong(
                "sample_rate", f"sound is {facts.sample_rate} Hz, the plan is {plan.audio_rate} Hz"
            )
        if facts.channels != 2:
            wrong("channels", f"sound has {facts.channels} channel(s), expected stereo")
    frame = float(1 / plan.rate)
    late_allowed = 0.0
    if facts.audio_codec == "aac" and facts.sample_rate:
        late_allowed = AAC_SLACK_FRAMES * AAC_FRAME_SAMPLES / facts.sample_rate
    if facts.duration_s is None:
        wrong("duration", "the file states no duration")
    elif not -frame - 1e-6 <= facts.duration_s - plan.seconds <= max(frame, late_allowed) + 1e-6:
        wrong(
            "duration",
            f"duration is {facts.duration_s:.3f} s, the plan is {plan.seconds:.3f} s "
            f"({plan.length} frames); more than one frame of {frame:.3f} s apart"
            + (
                f" (AAC sound may run {late_allowed:.3f} s past the picture)"
                if late_allowed
                else ""
            ),
        )
    if facts.video_frames is not None and facts.video_frames != plan.length:
        wrong("frame_count", f"file holds {facts.video_frames} frames, the plan {plan.length}")
    return found


def _planned_stretches(
    plan: RenderPlan, kinds: tuple[str, ...], freeze: bool
) -> list[tuple[float, float]]:
    """Stretches of the plan where black, or a still picture, is the plan itself."""
    rate = plan.rate

    def wanted(piece: Piece) -> bool:
        if freeze:
            return piece.kind in ("title", "black", "still") or piece.freeze
        return piece.kind in kinds

    stretches = [
        (float(piece.start / rate), float(piece.end / rate))
        for piece in plan.pieces
        if wanted(piece)
    ]
    if not freeze and "black" in kinds:
        stretches += [
            (float((piece.start - joint.head) / rate), float((piece.start + joint.tail) / rate))
            for piece in plan.pieces
            if (joint := piece.joint) is not None and joint.applied.effect.dip == "black"
        ]
    return stretches


def _covered(start: float, end: float, planned: list[tuple[float, float]], slack: float) -> bool:
    return any(a - slack <= start and end <= b + slack for a, b in planned)


def unplanned(
    found: list[tuple[float, float]], planned: list[tuple[float, float]], plan: RenderPlan
) -> list[tuple[float, float]]:
    slack = SLACK_FRAMES / float(plan.rate)
    return [each for each in found if not _covered(each[0], each[1], planned, slack)]


def card_windows(
    plan: RenderPlan,
    entries: Sequence[Mapping[str, Any]],
    *,
    overlays: Sequence[GraphicOverlay] | None = None,
    prober: Prober | None = None,
) -> list[tuple[float, float]]:
    """Where an end card intentionally covers the picture, bounded by the clip's length."""
    prober = prober or FfprobeProber()
    windows = []
    for index, entry in enumerate(entries):
        if entry.get("page") != END_CARD_PAGE:
            continue
        if overlays is None:
            start = start_of(plan, entry)
            shown = entry.get("duration")
            duration = (
                float(shown)
                if shown is not None
                else float(resolve_template("end_card", entry.get("params")).params["duration"])
            )
            length = float(frame_count(duration, plan.rate) / plan.rate)
            if shown is not None:
                length = min(length, duration)
        else:
            overlay = overlays[index]
            start = overlay.start_s
            facts = prober.probe(overlay.path)
            if facts.video_frames is not None and facts.fps:
                length = float(facts.video_frames / facts.fps)
            elif facts.has_video and not facts.has_audio and facts.duration_s is not None:
                length = facts.duration_s
            else:
                LOG.warning("cannot establish end-card coverage for %s", overlay.path)
                continue
            if overlay.duration_s is not None:
                length = min(length, overlay.duration_s)
        end = min(plan.seconds, start + length)
        if start < end:
            windows.append((start, end))
    return windows


def _shot_at(plan: RenderPlan, start: float, end: float) -> str:
    middle = (start + end) / 2
    for piece in plan.pieces:
        if piece.start / plan.rate <= middle < piece.end / plan.rate:
            return piece.shot_id
    return plan.pieces[-1].shot_id


def parse_stretches(
    text: str, *, picture_end_s: float | None = None
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """The black and the frozen stretches that blackdetect and freezedetect logged."""
    black = [(float(m["start"]), float(m["end"])) for m in _BLACK.finditer(text)]
    starts = [float(m["value"]) for m in _FREEZE_START.finditer(text)]
    ends = [float(m["value"]) for m in _FREEZE_END.finditer(text)]
    frozen = list(zip(starts, ends, strict=False))
    # freezedetect cannot emit an end event without a changed frame.
    if len(starts) > len(ends) and picture_end_s is not None and picture_end_s > starts[-1]:
        frozen.append((starts[-1], picture_end_s))
    return black, frozen


def parse_loudness(text: str) -> tuple[float | None, float | None]:
    """Integrated LUFS and true peak (dBFS) from the summary of ebur128, None when silent."""

    def value(match: re.Match[str] | None) -> float | None:
        if match is None or match["value"] == "-inf":
            return None
        return float(match["value"])

    # The summary comes last, after the running lines.
    summary = text[text.rfind("Summary:") :] if "Summary:" in text else text
    return value(_INTEGRATED.search(summary)), value(_PEAK.search(summary))


def _freeze_findings(plan: RenderPlan, stretches: list[tuple[float, float]]) -> list[Finding]:
    """One finding for each shot that holds still where the plan does not say so."""
    by_shot: dict[str, list[tuple[float, float]]] = {}
    for stretch in stretches:
        by_shot.setdefault(_shot_at(plan, *stretch), []).append(stretch)
    found = []
    for shot_id, held in by_shot.items():
        total = sum(end - start for start, end in held)
        found.append(
            Finding(
                Level.WARN,
                "unplanned_freeze",
                f"shot {shot_id} holds a frozen picture {len(held)} time(s), {total:.2f} s in "
                f"all, first at {_stretch_text(*held[0])}",
                {
                    "shot_id": shot_id,
                    "count": len(held),
                    "seconds": round(total, 3),
                    "stretches": [[round(a, 3), round(b, 3)] for a, b in held],
                },
            )
        )
    return found


def voice_windows(plan: RenderPlan) -> list[tuple[float, float]]:
    """Where the plan has speech: the voice stems, merged, in seconds. The own sound of a take is
    left out because the plan does not tell speech from effects there."""
    rate = plan.rate
    raw = [(part.start, part.start + part.frames) for part in plan.parts if part.voice]
    merged: list[list[int]] = []
    for start, end in sorted(raw):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(float(a / rate), float(b / rate)) for a, b in merged]


def _voiceless_findings(plan: RenderPlan, frozen: list[tuple[float, float]]) -> list[Finding]:
    """Frozen picture and no voice at once. The plan's voice windows decide, not a silence scan of
    the mix: a bed or an effect makes the mix non-silent, and no second pass over a long file is
    spent. A film with no speech in its plan has no such finding."""
    speech = voice_windows(plan)
    if not speech:
        return []
    quiet: list[tuple[float, float]] = []
    for start, end in frozen:
        cursor = start
        for a, b in speech:
            if b <= cursor or a >= end:
                continue
            if a > cursor:
                quiet.append((cursor, a))
            cursor = max(cursor, b)
        if cursor < end:
            quiet.append((cursor, end))
    long = [each for each in quiet if each[1] - each[0] >= VOICELESS_FREEZE_MIN_S]
    if not long:
        return []
    total = sum(end - start for start, end in long)
    return [
        Finding(
            Level.WARN,
            "frozen_without_voice",
            f"the picture is frozen with no voice {len(long)} time(s), {total:.2f} s in all, "
            f"first at {_stretch_text(*long[0])}",
            {
                "count": len(long),
                "seconds": round(total, 3),
                "stretches": [[round(a, 3), round(b, 3)] for a, b in long],
            },
        )
    ]


def check_voice_cut(plan: RenderPlan) -> list[Finding]:
    """A voice stem that runs past the end of the film is heard as a line cut short."""
    return [
        Finding(
            Level.ERROR,
            "voice_cut",
            f"voice stem {stem_id} runs {seconds:.2f} s past the end of the film and is cut "
            "there; lengthen the last shot or move the line earlier, then bind and render again",
            {"stem_id": stem_id, "seconds": round(seconds, 3)},
        )
        for stem_id, seconds in plan.cut_voice
    ]


def check_stem_lengths(plan: RenderPlan) -> list[Finding]:
    """A stem that asks for more than its file holds, and music that stops before the film does."""
    found = [
        Finding(
            Level.WARN,
            "stem_short",
            f"stem {stem_id} asks {asked:.2f} s but its file holds {held:.2f} s after trim_from_s "
            "and plays that long; set `loop: true` (a hard repeat, no crossfade) or add a second "
            "stem with trim_from_s and fades after it",
            {"stem_id": stem_id, "asked_s": round(asked, 3), "held_s": round(held, 3)},
        )
        for stem_id, asked, held in plan.short_stems
    ]
    if plan.music_tail is not None:
        stops, left = plan.music_tail
        if left > 1 / float(plan.rate):
            found.append(
                Finding(
                    Level.INFO,
                    "music_ends_early",
                    f"the music stops at {stops:.2f} s and the film runs {left:.2f} s more in "
                    "silence of music; set `loop: true` (a hard repeat, no crossfade) or add a "
                    "second stem with trim_from_s and fades",
                    {"stops_s": round(stops, 3), "left_s": round(left, 3)},
                )
            )
    return found


class Verifier:
    """Verifies a rendered file; `prober` reads its streams and ffmpeg measures it."""

    def __init__(self, prober: Prober, program: str | None = None) -> None:
        self._prober = prober
        self._program = program or shutil.which("ffmpeg")
        self._sampler = FrameSampler(self._program)

    def verify(
        self,
        path: Path,
        plan: RenderPlan,
        target_lufs: float | None = None,
        cards: Sequence[tuple[float, float]] = (),
    ) -> list[Finding]:
        facts = self._prober.probe(path)
        found = check_streams(facts, plan) + check_voice_cut(plan) + check_stem_lengths(plan)
        LOG.info("verify %s: %d stream finding(s)", path.name, len(found))
        if facts.has_video:
            found += self._gaps(path, plan, facts.fps or plan.rate, cards)
            found += self._scopes(path, plan)
            found += self._poster(path)
        if facts.has_audio:
            found += self._loudness(path, plan, target_lufs)
        return found

    def _analyse(self, path: Path, args: list[str]) -> str:
        if self._program is None:
            raise FfkitError("ffmpeg is not on the PATH of this run")
        argv = [self._program, "-nostdin", "-hide_banner", "-nostats", "-i", str(path), *args]
        argv += ["-f", "null", "-"]
        LOG.debug("analysing: %s", " ".join(argv))
        try:
            return run_tool(argv, ANALYSIS_TIMEOUT_S).stderr_text
        except ToolError as error:
            raise FfkitError(f"ffmpeg cannot measure {path.name}: {error}") from error

    def _gaps(
        self,
        path: Path,
        plan: RenderPlan,
        picture_rate: Fraction,
        cards: Sequence[tuple[float, float]] = (),
    ) -> list[Finding]:
        chain = (
            f"blackdetect=d={BLACK_MIN_S}:pix_th={BLACK_PIXEL_THRESHOLD},"
            f"freezedetect=n={FREEZE_NOISE}:d={FREEZE_MIN_S}"
        )
        report = self._analyse(
            path,
            [
                "-map",
                "0:v:0",
                "-an",
                "-vf",
                chain,
                "-fps_mode",
                "passthrough",
                "-progress",
                "pipe:2",
            ],
        )
        counts = _PROGRESS_FRAMES.findall(report)
        # Use decoded picture frames so audio padding cannot extend the freeze.
        picture_end = float(int(counts[-1]) / picture_rate) if counts else None
        black, frozen = parse_stretches(report, picture_end_s=picture_end)
        found: list[Finding] = []
        dark = _planned_stretches(plan, ("black",), False) + list(cards)
        for start, end in unplanned(black, dark, plan):
            found.append(
                Finding(
                    Level.WARN, "unplanned_black", f"black picture at {_stretch_text(start, end)}"
                )
            )
        planned = _planned_stretches(plan, (), True) + list(cards)
        loose = unplanned(frozen, planned, plan)
        return found + _freeze_findings(plan, loose) + _voiceless_findings(plan, loose)

    def _poster(self, path: Path) -> list[Finding]:
        """A first frame of one flat tone is a poor poster: no picture and no title on it."""
        try:
            spread = self._sampler.first_frame_luma_range(path)
        except FfkitError as error:
            LOG.warning("poster check of %s skipped: %s", path.name, error)
            return []
        if spread > POSTER_SOLID_MAX_RANGE:
            return []
        return [
            Finding(
                Level.WARN,
                "poster_solid",
                f"frame 0 is one flat tone (luma range {spread}): a player that shows the first "
                "frame as the poster shows nothing; open on the picture or the title card",
                {"luma_range": spread},
            )
        ]

    def _scopes(self, path: Path, plan: RenderPlan) -> list[Finding]:
        """Clipping, range and colour continuity of the shots; warnings only."""
        shots = [
            piece
            for piece in plan.pieces
            if piece.kind in ("take", "still") and piece.scene_id and not piece.freeze
        ]
        if not shots:
            return []
        numbers = {
            piece.shot_id: sorted(
                {
                    min(
                        plan.length - 1,
                        piece.start + piece.frames * (2 * i + 1) // (2 * SCOPE_FRAMES),
                    )
                    for i in range(SCOPE_FRAMES)
                }
            )
            for piece in shots
        }
        every = [n for each in numbers.values() for n in each]
        try:
            pictures = self._sampler.output_frames(path, every)
            signals = self._sampler.output_signals(path, every)
        except FfkitError as error:
            LOG.warning("scope checks of %s skipped: %s", path.name, error)
            return [Finding(Level.WARN, "scopes_skipped", f"scope checks could not run: {error}")]
        scopes: list[ShotScope] = []
        for piece in shots:
            picked = numbers[piece.shot_id]
            brng = sum(signals[n].brng_pct for n in picked) / len(picked)
            sat = sum(signals[n].satavg for n in picked) / len(picked)
            origin = (str(piece.source.path), piece.seek_s) if piece.source else ("", 0.0)
            scope = measure_shot(
                piece.shot_id, piece.scene_id, [pictures[n] for n in picked], brng, sat, origin
            )
            if brng > BRNG_WARN_PCT:
                scope = replace(scope, source_brng_pct=self._source_brng(piece, picked, plan))
            scopes.append(scope)
        found = [
            Finding(Level(each.severity), each.code, each.message, each.data)
            for each in scope_notices(scopes)
        ]
        found.append(
            Finding(
                Level.INFO,
                "scopes",
                f"{len(scopes)} shot(s) measured for clipping, range and colour continuity",
                {"shots": [each.as_dict() for each in scopes]},
            )
        )
        return found

    def _source_brng(self, piece: Piece, picked: list[int], plan: RenderPlan) -> float | None:
        """Out-of-range share of the source at the moments the output frames were taken from;
        None when the shot is not a plain read of a video file or the source cannot be sampled."""
        if piece.source is None or piece.source.is_image or piece.retimed:
            return None
        moments = [piece.seek_s + (n - piece.start) / float(plan.rate) for n in picked]
        try:
            return self._sampler.source_brng(piece.source.path, moments)
        except FfkitError as error:
            LOG.warning("source range of shot %s not measured: %s", piece.shot_id, error)
            return None

    def _loudness(self, path: Path, plan: RenderPlan, target: float | None) -> list[Finding]:
        text = self._analyse(path, ["-vn", "-af", "ebur128=peak=true"])
        integrated, peak = parse_loudness(text)
        if integrated is None:
            return [Finding(Level.WARN, "silent", "the sound is silent: no loudness to measure")]
        found = [
            Finding(
                Level.INFO,
                "loudness",
                f"integrated {integrated:.1f} LUFS, true peak "
                f"{'n/a' if peak is None else f'{peak:.1f} dBFS'}",
            )
        ]
        if plan.loudnorm is not None:
            return found + check_loudness_target(integrated, peak, plan.loudnorm)
        goal = target if target is not None else plan.loudness_lufs
        if goal is not None and abs(integrated - goal) > 1.0:
            found.append(
                Finding(
                    Level.INFO,
                    "loudness_target",
                    f"{integrated - goal:+.1f} LU from the {goal:g} LUFS target; delivery sets it",
                )
            )
        return found


def check_loudness_target(integrated: float, peak: float | None, goal: Loudness) -> list[Finding]:
    """A plan that normalises promised a level and a peak ceiling; a file off either is warned."""
    found: list[Finding] = []
    if abs(integrated - goal.lufs) > LOUDNESS_TOLERANCE_LU:
        found.append(
            Finding(
                Level.WARN,
                "loudness_off_target",
                f"integrated {integrated:.1f} LUFS is {integrated - goal.lufs:+.1f} LU from the "
                f"{goal.lufs:g} LUFS target (more than {LOUDNESS_TOLERANCE_LU} LU)",
            )
        )
    if peak is not None and peak > goal.true_peak + 1e-6:
        found.append(
            Finding(
                Level.WARN,
                "true_peak_over_target",
                f"true peak {peak:.1f} dBTP is above the {goal.true_peak:g} dBTP target",
            )
        )
    return found


def check_reel_captions(plan: RenderPlan) -> list[Finding]:
    """The hard rule for a reel: a vertical video with speech carries burned-in captions."""
    spoken = any(piece.sound == "own" for piece in plan.pieces)
    if plan.height <= plan.width or not spoken or plan.captions is not None:
        return []
    return [
        Finding(
            Level.ERROR,
            "captions_missing",
            "the reel is vertical and has a shot with voice on, but no burned-in captions; a "
            "vertical video with speech always gets them (`ffkit captions cards ... --reel`, "
            "then `captions` in the reel edit), or set voice off on shots with nothing to caption",
        )
    ]


def check_logo_sizes(logos: Sequence[LogoCue], width: int, height: int) -> list[Finding]:
    """A logo drawn so narrow that the words of a wordmark cannot be read; nothing is resized."""
    floor = LOGO_MIN_SHORT_SIDE_SHARE * min(width, height)
    found = []
    for cue in logos:
        drawn = cue.size * width
        if drawn >= floor:
            continue
        message = (
            f"logo {cue.cue_id} is drawn {drawn:.0f} px wide on a {width}x{height} frame, under "
            f"{floor:.0f} px, where the letters of a wordmark blur; raise its size in the "
            f"package to {floor / width:.2f} or more"
        )
        data: dict[str, object] = {
            "cue_id": cue.cue_id,
            "drawn_px": round(drawn),
            "floor_px": round(floor),
        }
        found.append(Finding(Level.WARN, "logo_small", message, data))
    return found


def has_errors(findings: list[Finding]) -> bool:
    return any(each.level is Level.ERROR for each in findings)


def report_text(findings: list[Finding]) -> str:
    lines = [f"{each.level.value:5} {each.code}: {each.message}" for each in findings]
    lines.append("verdict: " + ("FAILED" if has_errors(findings) else "passed"))
    return "\n".join(lines) + "\n"


def report_json(findings: list[Finding], *, coverage: Mapping[str, str] | None = None) -> str:
    document: dict[str, object] = {
        "verdict": "failed" if has_errors(findings) else "passed",
        "findings": [
            {
                "level": each.level.value,
                "code": each.code,
                "message": each.message,
                **({"data": each.data} if each.data else {}),
            }
            for each in findings
        ],
    }
    if coverage is not None:
        document["coverage"] = coverage
    return json.dumps(document, indent=2) + "\n"
