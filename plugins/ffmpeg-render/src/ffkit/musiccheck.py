"""Measures a generated music bed against the composition plan it was made from, with numpy and
ffmpeg alone: tempo against the bpm asked for, how steady the beat is, the level of every section,
the strongest hit at each section start, and the loudness.

The plan is the request that `dvr-music-plan` of the davinci-resolve plugin writes; beats come from
the tracker of `ffkit beats`. Every threshold is a heuristic, measured on synthetic beds only."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from ffkit import beats as beating
from ffkit.errors import FfkitError
from ffkit.mediarun import ToolError, run_tool
from ffkit.verify import parse_loudness

LOG = logging.getLogger(__name__)

Floats = NDArray[np.float64]

# A hit is a surge under this edge, where kick and bass carry its weight.
LOW_BAND_HZ = 150.0
# The top band starts here, where hats and air sit.
HIGH_BAND_HZ = 4_000.0
# Fewer beats than this cannot say how steady a grid is.
MIN_BEATS = 4
BEATS_PER_BAR = 4
# Seconds before and after a section start where its hit is looked for; a music model lands
# accents near an edge, not on it.
HIT_WINDOW_S = (0.4, 0.8)
# Takes of a music model ran tens of milliseconds over the length asked for: slack is normal.
PLAN_TOLERANCE_S = 0.125
# Added to an RMS before its logarithm, so silence reads -240 dB and never minus infinity.
SILENCE_FLOOR = 1e-12
# A measured downbeat marks the tracked beat nearest it when it lies within this share of the
# interval beside that beat.
DOWNBEAT_MATCH = 0.25
# ffmpeg prints this integrated loudness for a sound under the meter's absolute gate.
LOUDNESS_GATE_LUFS = -70.0
METER_TIMEOUT_S = 300.0
# A request holds a few chunks; a file far over this is not one.
MAX_PLAN_BYTES = 1 << 20
BarSource = Literal["measured downbeats", "4/4 low-band rule"]


class PlanCheckError(FfkitError):
    """A bed cannot be measured: it will not decode, is silent or short, or has no steady beat."""


@dataclass(frozen=True)
class Span:
    """A named stretch of the track in seconds from its start, such as one section of the plan."""

    name: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class BeatFit:
    bpm: float
    first_beat_s: float
    jitter_ms: float
    beats: int


@dataclass(frozen=True)
class SectionLevel:
    name: str
    start_s: float
    end_s: float
    rms_db: float
    low_db: float
    high_db: float


@dataclass(frozen=True)
class SectionHit:
    """The strongest onset around the start of a section: when it came and how high it rose."""

    name: str
    planned_s: float
    time_s: float
    height: float


@dataclass(frozen=True)
class Loudness:
    integrated: float
    true_peak: float


@dataclass(frozen=True)
class Analysis:
    """Everything measured on one file against its plan; `file` is the path as it was given."""

    file: str
    duration_s: float
    plan_end_s: float
    expected_bpm: float
    beat_fit: BeatFit
    bar_beats: tuple[int, ...]
    bars_from: BarSource
    loudness: Loudness
    sections: tuple[SectionLevel, ...]
    hits: tuple[SectionHit, ...]

    @property
    def bpm_vs_plan_percent(self) -> float:
        return (self.beat_fit.bpm / self.expected_bpm - 1) * 100


def spans_from_plan(plan: object) -> list[Span]:
    """The sections of a request's composition plan, laid end to end from 0 s by their chunks."""
    chunks = plan.get("chunks") if isinstance(plan, Mapping) else None
    if not isinstance(chunks, list) or not chunks:
        raise PlanCheckError("the composition plan must hold a non-empty list under 'chunks'")
    spans: list[Span] = []
    # Whole milliseconds add up exactly, where seconds would drift in the last digits.
    clock_ms = 0
    for position, chunk in enumerate(chunks):
        where = f"chunks[{position}]"
        text = chunk.get("text") if isinstance(chunk, Mapping) else None
        length = chunk.get("duration_ms") if isinstance(chunk, Mapping) else None
        if not isinstance(text, str) or not text.startswith("[") or "]" not in text:
            raise PlanCheckError(f"{where}.text must start with the section name in [brackets]")
        name = text[1 : text.index("]")]
        if not name.strip():
            raise PlanCheckError(f"{where}.text has an empty section name")
        if not isinstance(length, int) or isinstance(length, bool) or length < 1:
            raise PlanCheckError(
                f"{where}.duration_ms must be a whole number of ms, got {length!r}"
            )
        spans.append(Span(name, clock_ms / 1000, (clock_ms + length) / 1000))
        clock_ms += length
    return spans


def require_bpm(bpm: float) -> float:
    if not math.isfinite(bpm) or bpm <= 0:
        raise PlanCheckError(f"--bpm must be a positive number, got {bpm!r}")
    return bpm


def _no_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f"the key {key!r} appears twice in one object")
        found[key] = value
    return found


def read_plan(path: Path) -> list[Span]:
    """The sections of the composition plan in a request file; every complaint names the file."""
    try:
        if path.stat().st_size > MAX_PLAN_BYTES:
            raise PlanCheckError(f"{path} is larger than {MAX_PLAN_BYTES} bytes")
        # utf-8-sig, because editors on other systems put a byte-order mark in front of JSON.
        request = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_no_repeats)
    except OSError as error:
        raise PlanCheckError(f"cannot read the plan {path}: {error}") from error
    except ValueError as error:
        raise PlanCheckError(f"{path} is not valid JSON: {error}") from error
    plan = request.get("composition_plan") if isinstance(request, dict) else None
    try:
        spans = spans_from_plan(plan)
    except PlanCheckError as error:
        raise PlanCheckError(f"{path}: {error}") from error
    LOG.info("read %d sections from %s", len(spans), path)
    return spans


def fit_beats(times: Floats) -> BeatFit:
    """A least-squares line through the beats: its slope is the tempo, its residual the jitter."""
    if len(times) < MIN_BEATS:
        raise PlanCheckError(f"need at least {MIN_BEATS} beats to fit a grid, got {len(times)}")
    if np.any(np.diff(times) <= 0):
        raise PlanCheckError("the beat times must increase")
    index = np.arange(len(times), dtype=np.float64)
    period, first = np.polyfit(index, times, 1)
    residual = times - (first + period * index)
    return BeatFit(float(60.0 / period), float(first), float(residual.std() * 1000), len(times))


def band_db(samples: Floats, rate: int, low_hz: float | None, high_hz: float | None) -> float:
    """RMS level in dBFS of the spectrum from `low_hz` up to `high_hz`; None leaves an edge open."""
    spectrum = np.fft.rfft(samples)
    freqs = np.fft.rfftfreq(len(samples), 1.0 / rate)
    keep = np.ones_like(freqs, dtype=bool)
    if low_hz is not None:
        keep &= freqs >= low_hz
    if high_hz is not None:
        keep &= freqs < high_hz
    filtered = np.fft.irfft(np.where(keep, spectrum, 0), n=len(samples))
    return float(20 * np.log10(np.sqrt(np.mean(filtered**2)) + SILENCE_FLOOR))


def section_levels(samples: Floats, rate: int, spans: Sequence[Span]) -> list[SectionLevel]:
    """Level of every section as a whole, under LOW_BAND_HZ and over HIGH_BAND_HZ, in dBFS."""
    levels: list[SectionLevel] = []
    for span in spans:
        chunk = samples[int(span.start_s * rate) : int(span.end_s * rate)]
        if len(chunk) == 0:
            raise PlanCheckError(
                f"section {span.name!r} ({span.start_s:g}-{span.end_s:g} s) has no sound: "
                f"the track lasts {len(samples) / rate:g} s"
            )
        levels.append(
            SectionLevel(
                span.name,
                span.start_s,
                span.end_s,
                band_db(chunk, rate, None, None),
                band_db(chunk, rate, None, LOW_BAND_HZ),
                band_db(chunk, rate, HIGH_BAND_HZ, None),
            )
        )
    return levels


def hits_at(
    envelope: Floats, spans: Sequence[Span], window: tuple[float, float] = HIT_WINDOW_S
) -> list[SectionHit]:
    """The strongest onset around each section start, `window` seconds before and after it."""
    times = np.arange(len(envelope)) * beating.FRAME_S
    found: list[SectionHit] = []
    for span in spans:
        inside = np.flatnonzero(
            (times >= span.start_s - window[0]) & (times < span.start_s + window[1])
        )
        if len(inside) == 0:
            raise PlanCheckError(f"the window around {span.name!r} at {span.start_s:g} s is empty")
        peak = int(inside[np.argmax(envelope[inside])])
        found.append(
            SectionHit(span.name, span.start_s, times[peak] + beating.ONSET_LAG_S, envelope[peak])
        )
    return found


def bars_by_low_band(
    low: Floats, frames: Sequence[int], per_bar: int = BEATS_PER_BAR
) -> tuple[int, ...]:
    """The tracked beats that start a bar when every bar has `per_bar` beats: the position in the
    bar whose beats carry the most low-band onset strength is taken as the first."""
    if len(frames) < per_bar:
        raise PlanCheckError(f"need one bar ({per_bar} beats) to find the downbeat")
    return tuple(range(beating.bar_phase(low, frames, per_bar), len(frames), per_bar))


def bars_on_downbeats(beat_times: Floats, downbeats_s: Sequence[float]) -> tuple[int, ...]:
    """The tracked beat nearest each measured downbeat, so a bar of another length keeps its
    place; a downbeat with no tracked beat close to it starts no bar."""
    intervals = np.diff(beat_times)
    found: list[int] = []
    for time in downbeats_s:
        index = int(np.argmin(np.abs(beat_times - time)))
        beside = float(intervals[max(index - 1, 0) : index + 1].min())
        close = abs(float(beat_times[index]) - time) <= DOWNBEAT_MATCH * beside
        if close and (not found or index > found[-1]):
            found.append(index)
    return tuple(found)


def _measure_loudness(path: Path) -> Loudness:
    argv = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0"]
    argv += ["-af", "ebur128=peak=true", "-f", "null", "-"]
    try:
        done = run_tool(argv, METER_TIMEOUT_S)
    except ToolError as error:
        raise PlanCheckError(f"ffmpeg cannot measure the loudness of {path}: {error}") from error
    integrated, peak = parse_loudness(done.stderr_text)
    if integrated is None or peak is None or integrated <= LOUDNESS_GATE_LUFS:
        raise PlanCheckError(f"{path} is too quiet to measure: nothing rises above the gate")
    return Loudness(integrated, peak)


def check_file(
    path: Path, spans: Sequence[Span], bpm: float, downbeats_s: Sequence[float] | None = None
) -> Analysis:
    """Tempo, steadiness, level per section, hits at section starts and loudness of one file;
    bars start on `downbeats_s` when they were measured, else by the 4/4 energy rule."""
    if not path.is_file():
        raise PlanCheckError(f"sound file not found: {path}")
    try:
        sound = beating.decode(path)
    except beating.BeatsError as error:
        raise PlanCheckError(str(error)) from error
    duration = len(sound) / beating.RATE
    plan_end = max(span.end_s for span in spans)
    if plan_end - duration > PLAN_TOLERANCE_S:
        raise PlanCheckError(
            f"{path} lasts {duration:.3f} s but the plan runs to {plan_end:.3f} s: it is shorter "
            f"than the plan by more than {PLAN_TOLERANCE_S:g} s"
        )
    if float(np.abs(sound).max()) < 1e-4:
        raise PlanCheckError(f"{path} is silent")
    if duration < MIN_BEATS * 60.0 / bpm:
        raise PlanCheckError(f"{path} lasts {duration:.3f} s, too short to hold {MIN_BEATS} beats")
    loudness = _measure_loudness(path)
    envelope, low = beating.onsets(sound)
    frames = beating.track(envelope, bpm)
    if len(frames) < MIN_BEATS:
        raise PlanCheckError(
            f"found {len(frames)} beats in {path}, need {MIN_BEATS} to fit a grid: "
            "the track may have no steady beat"
        )
    beat_times = np.asarray(frames, dtype=np.float64) * beating.FRAME_S + beating.ONSET_LAG_S
    fit = fit_beats(beat_times)
    bars_from: BarSource = "4/4 low-band rule"
    bars = bars_by_low_band(low, frames)
    if downbeats_s is not None:
        bars_from, bars = "measured downbeats", bars_on_downbeats(beat_times, downbeats_s)
        if not bars:
            raise PlanCheckError(
                f"none of the {len(downbeats_s)} measured downbeats falls on a beat tracked in "
                f"{path}"
            )
    analysis = Analysis(
        file=str(path),
        duration_s=duration,
        plan_end_s=plan_end,
        expected_bpm=bpm,
        beat_fit=fit,
        bar_beats=bars,
        bars_from=bars_from,
        loudness=loudness,
        sections=tuple(section_levels(sound, beating.RATE, spans)),
        hits=tuple(hits_at(envelope, spans)),
    )
    LOG.info(
        "%s: %.2f bpm (%+.2f %% against the plan), jitter %.1f ms, %.1f LUFS",
        path,
        fit.bpm,
        analysis.bpm_vs_plan_percent,
        fit.jitter_ms,
        loudness.integrated,
    )
    return analysis


def write_json(path: Path, analyses: Sequence[Analysis]) -> None:
    """Writes the raw numbers to a new file; an existing file is never touched."""
    text = json.dumps([asdict(each) for each in analyses], indent=2, allow_nan=False)
    try:
        # Exclusive create, so a parallel run cannot slip in between a check and the write.
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except FileExistsError as error:
        raise PlanCheckError(f"{path} exists; ffkit never overwrites, name a new file") from error
    LOG.info("wrote the numbers of %d files to %s", len(analyses), path)


SECTION_HEAD = (
    "section",
    "from s",
    "to s",
    "rms dB",
    "low dB",
    "high dB",
    "hit s",
    "off s",
    "height",
)


def _section_rows(analysis: Analysis) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = [SECTION_HEAD]
    for level, hit in zip(analysis.sections, analysis.hits, strict=True):
        rows.append(
            (
                level.name,
                f"{level.start_s:.3f}",
                f"{level.end_s:.3f}",
                f"{level.rms_db:.1f}",
                f"{level.low_db:.1f}",
                f"{level.high_db:.1f}",
                f"{hit.time_s:.3f}",
                f"{hit.time_s - hit.planned_s:+.3f}",
                f"{hit.height:.2f}",
            )
        )
    return rows


def format_report(analysis: Analysis) -> str:
    """The report as the lines the command prints: file, tempo, downbeat, loudness, sections."""
    fit, bars = analysis.beat_fit, analysis.bar_beats
    starts = ", ".join(str(beat) for beat in bars[:3]) + (", ..." if len(bars) > 3 else "")
    rows = _section_rows(analysis)
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    table = [
        "  "
        + "  ".join(
            [row[0].ljust(widths[0]), *(row[n].rjust(widths[n]) for n in range(1, len(row)))]
        )
        for row in rows
    ]
    lines = [
        f"{analysis.file}: {analysis.duration_s:.3f} s, plan {analysis.plan_end_s:.3f} s",
        f"  tempo     {fit.bpm:.2f} bpm, {analysis.bpm_vs_plan_percent:+.2f} % against "
        f"{analysis.expected_bpm:g}; {fit.beats} beats from {fit.first_beat_s:.3f} s, "
        f"jitter {fit.jitter_ms:.1f} ms",
        f"  downbeat  bars start on tracked beats {starts} (the first tracked beat is 0; "
        f"{len(bars)} bars by the {analysis.bars_from})",
        f"  loudness  {analysis.loudness.integrated:.1f} LUFS, true peak "
        f"{analysis.loudness.true_peak:.1f} dBTP",
        *table,
    ]
    return "\n".join(lines)
