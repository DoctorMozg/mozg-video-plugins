"""The arithmetic of `ffkit scan` on plain arrays: no ffmpeg, no files. Every threshold here is a
heuristic, tuned by eye on a handful of clips and meant to be moved with `Settings`."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import reduce
from itertools import pairwise
from operator import add
from typing import Any

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float64]

KIND_MOTION = "motion"
KIND_SOUND = "sound"
FLOOR_PERCENTILE = 20


@dataclass(frozen=True)
class Settings:
    """Heuristics of the scan. Strengths run from 0 to 1."""

    # A mean absolute grey-level change this far over the shot's floor counts as full strength.
    motion_unit: float = 10.0
    # A sound this many dB over the quiet just before it counts as full strength.
    sound_unit_db: float = 24.0
    min_motion_strength: float = 0.12
    min_sound_strength: float = 0.3
    peak_radius_s: float = 0.5
    floor_window_s: float = 1.5
    merge_s: float = 0.15
    # A window loses up to `spread_weight` of score as the 75th percentile of the share of the frame
    # changing at once reaches `spread_full`: something near the lens, or a shaking camera.
    spread_weight: float = 0.3
    spread_full: float = 0.3
    min_window_s: float = 1.0
    max_window_s: float = 6.0
    lead_s: float = 0.5
    min_tail_s: float = 0.5
    max_tail_s: float = 3.0
    overlap_limit: float = 0.5


@dataclass(frozen=True)
class Peak:
    """An action: `onset_t` is where it starts to rise, `t` where it tops out."""

    t: float
    onset_t: float
    strength: float
    kind: str
    kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class Phrase:
    start: float
    end: float
    # Not part of equality: two transcripts of the same timing are the same phrases.
    text: str = field(default="", compare=False)


@dataclass(frozen=True)
class Candidate:
    start: float
    end: float
    score: float
    reasons: tuple[str, ...] = field(default_factory=tuple)
    # Fields a mode adds to the candidate's entry in the scan file, e.g. the words of speech mode.
    details: dict[str, Any] = field(default_factory=dict)


def shot_bounds(cuts: list[float], duration: float) -> list[tuple[float, float]]:
    edges = [0.0, *cuts, duration]
    return [(a, b) for a, b in pairwise(edges) if b > a]


def step_of(t: float, step: float) -> int:
    """The index of the first sample at or after `t`: the sample that carries a change at `t`."""
    return int(np.ceil(t / step - 1e-9))


def normalise_motion(raw: Floats, cuts: list[float], step: float, unit: float) -> Floats:
    """The excess of each sample over its own shot's quiet level, in units of `unit`.

    The sample that spans a cut is set to the level of the shot it opens, so a cut is not an
    action; a camera pan that never stops has a high floor and shows as nothing, which is wanted.
    The floor is a low percentile rather than the median: in a shot that is busy half the time the
    median would swallow the activity itself.
    """
    out = np.zeros_like(raw)
    if raw.size == 0:
        return out
    cut_steps = [min(max(step_of(t, step), 0), raw.size - 1) for t in cuts]
    edges = [0, *sorted(set(cut_steps)), raw.size]
    for lo, hi in pairwise(edges):
        if hi <= lo:
            continue
        # The first sample of a later shot spans the cut; the floor is taken without it.
        body = raw[lo + (1 if lo > 0 else 0) : hi]
        floor = float(np.percentile(body, FLOOR_PERCENTILE)) if body.size else float(raw[lo])
        out[lo:hi] = np.maximum(raw[lo:hi] - floor, 0.0)
        if lo > 0:
            out[lo] = 0.0
    return out / unit


def sound_onset_strength(
    frame_db: Floats, hop_s: float, floor_window_s: float, unit_db: float
) -> Floats:
    """Each frame's rise over the quiet that came before it, 0 to 1."""
    count = max(round(floor_window_s / hop_s), 2)
    if frame_db.size == 0:
        return frame_db.copy()
    padded = np.concatenate([np.full(count, frame_db[0]), frame_db])
    windows = np.lib.stride_tricks.sliding_window_view(padded[:-1], count)
    floor = np.percentile(windows, 25, axis=1)
    return np.asarray(np.clip((frame_db - floor) / unit_db, 0.0, 1.0), dtype=np.float64)


def pick_peaks(
    values: Floats, step: float, min_strength: float, radius_s: float, floor_window_s: float
) -> list[tuple[int, int, float]]:
    """Local maxima that stand out from the quiet before them, as (peak, onset, strength).

    A sample is a peak when nothing within `radius_s` is higher and it is above its left
    neighbour; its strength is the rise over the 25th percentile of the `floor_window_s` before
    it. The onset is the first sample of the climb that reaches a fifth of that rise.
    """
    size = values.size
    if size < 3:
        return []
    radius = max(round(radius_s / step), 1)
    window = max(round(floor_window_s / step), 2)
    found: list[tuple[int, int, float]] = []
    for i in range(1, size):
        v = values[i]
        if v <= values[i - 1] or v < values[max(0, i - radius) : i + radius + 1].max():
            continue
        before = values[max(0, i - window) : i]
        floor = float(np.percentile(before, 25)) if before.size else 0.0
        strength = float(v) - floor
        if strength < min_strength:
            continue
        onset = i
        limit = floor + 0.2 * strength
        while onset > max(0, i - window) and values[onset - 1] > limit:
            onset -= 1
        found.append((i, onset, strength))
    return found


def merge_peaks(peaks: list[Peak], merge_s: float) -> list[Peak]:
    """Peaks within `merge_s` of each other become one: the stronger one, reaching back to the
    earlier onset and naming both kinds."""
    merged: list[Peak] = []
    for peak in sorted(peaks, key=lambda p: p.t):
        if merged and peak.t - merged[-1].t <= merge_s:
            last = merged[-1]
            top = peak if peak.strength > last.strength else last
            kinds = tuple(sorted({*(last.kinds or (last.kind,)), *(peak.kinds or (peak.kind,))}))
            merged[-1] = Peak(top.t, min(last.onset_t, peak.onset_t), top.strength, top.kind, kinds)
        else:
            merged.append(peak)
    return merged


def _inside(phrases: list[Phrase], t: float) -> Phrase | None:
    return next((p for p in phrases if p.start < t < p.end), None)


@dataclass(frozen=True)
class Window:
    start: float
    end: float
    cuts_speech: bool = False


def fit_window(
    peak: Peak,
    motion: Floats,
    step: float,
    shot: tuple[float, float],
    phrases: list[Phrase],
    settings: Settings,
) -> Window | None:
    """The 1 to 6 s window around a peak, inside its shot, with edges off any spoken phrase when
    that can be done without leaving the shot or the length limits."""
    lo, hi = shot
    if hi - lo < settings.min_window_s:
        return None
    start = max(lo, peak.onset_t - settings.lead_s)
    top = round(peak.t / step)
    floor = 0.25 * (float(motion[top]) if top < motion.size else 0.0)
    end = peak.t + settings.min_tail_s
    limit = min(peak.t + settings.max_tail_s, hi)
    while end < limit:
        i = round(end / step)
        if i >= motion.size or motion[i] <= floor:
            break
        end += step
    end = min(end, hi)
    start, end = _grow(start, end, lo, hi, settings.min_window_s)
    cuts = False
    if phrases:
        start, end, cuts = _clear_speech(start, end, peak.t, shot, phrases, settings)
    end = min(end, start + settings.max_window_s)
    if end - start < settings.min_window_s * 0.999:
        return None
    return Window(round(start, 3), round(end, 3), cuts)


def _grow(start: float, end: float, lo: float, hi: float, minimum: float) -> tuple[float, float]:
    missing = minimum - (end - start)
    if missing <= 0:
        return start, end
    start = max(lo, start - missing / 2)
    end = min(hi, start + minimum)
    return max(lo, end - minimum), end


def _clear_speech(
    start: float,
    end: float,
    peak_t: float,
    shot: tuple[float, float],
    phrases: list[Phrase],
    settings: Settings,
) -> tuple[float, float, bool]:
    lo, hi = shot
    cuts = False
    cut = _inside(phrases, start)
    if cut:
        if cut.start >= lo and end - cut.start <= settings.max_window_s:
            start = cut.start
        elif cut.end < peak_t - 0.1 and end - cut.end >= settings.min_window_s:
            start = cut.end
        else:
            cuts = True
    cut = _inside(phrases, end)
    if cut:
        if cut.end <= hi and cut.end - start <= settings.max_window_s:
            end = cut.end
        elif cut.start > peak_t + 0.1 and cut.start - start >= settings.min_window_s:
            end = cut.start
        else:
            cuts = True
    return start, end, cuts


def _overlap(a: Candidate, b: Candidate) -> float:
    shared = min(a.end, b.end) - max(a.start, b.start)
    return max(shared, 0.0) / max(min(a.end - a.start, b.end - b.start), 1e-9)


def rank_candidates(
    peaks: list[Peak],
    motion: Floats,
    spread: Floats,
    silent: Floats,
    step: float,
    cuts: list[float],
    duration: float,
    phrases: list[Phrase],
    settings: Settings,
    top: int,
) -> list[Candidate]:
    """Windows around the peaks, best first. The score is a weighted sum, each part from 0 to 1:
    peak strength .55, motion variance in the window .25, sustained motion .10, speech .10, less
    up to .30 for a window in which much of the frame changes and .30 for one that cuts a phrase."""
    shots = shot_bounds(cuts, duration)
    biggest = max((p.strength for p in peaks), default=1.0) or 1.0
    made: list[Candidate] = []
    for peak in peaks:
        shot = next((s for s in shots if s[0] <= peak.t < s[1] + 1e-9), None)
        if shot is None:
            continue
        window = fit_window(peak, motion, step, shot, phrases, settings)
        if window is None:
            continue
        made.append(_score(peak, window, biggest, motion, spread, silent, step, phrases, settings))
    made.sort(key=lambda c: -c.score)
    kept: list[Candidate] = []
    for candidate in made:
        if all(_overlap(candidate, k) <= settings.overlap_limit for k in kept):
            kept.append(candidate)
        if len(kept) == top:
            break
    return kept


def _score(
    peak: Peak,
    window: Window,
    biggest: float,
    motion: Floats,
    spread: Floats,
    silent: Floats,
    step: float,
    phrases: list[Phrase],
    settings: Settings,
) -> Candidate:
    a, b = round(window.start / step), round(window.end / step) + 1
    inside = motion[a:b]
    variance = min(1.0, float(inside.std()) / 0.5) if inside.size else 0.0
    sustained = float((inside > 0.1).mean()) if inside.size else 0.0
    moved = float(np.percentile(spread[a:b], 75)) if spread.size and b > a else 0.0
    whole = [p for p in phrases if p.start >= window.start - 1e-6 and p.end <= window.end + 1e-6]
    strength = peak.strength / biggest
    crowding = settings.spread_weight * min(1.0, moved / settings.spread_full)
    terms = {
        "peak_strength": 0.55 * strength,
        "motion_variance": 0.25 * variance,
        "sustained_motion": 0.10 * sustained,
        "whole_phrase": 0.10 if whole else 0.0,
        "frame_change_penalty": -crowding,
        "cut_phrase_penalty": -0.30 if window.cuts_speech else 0.0,
    }
    score = reduce(add, terms.values())
    reasons = [f"{peak.kind} peak {peak.strength:.2f} at {peak.t:.2f} s"]
    if len(peak.kinds) > 1:
        reasons.append("motion and sound together")
    if variance > 0.5:
        reasons.append("motion varies through the window")
    if sustained > 0.5:
        reasons.append("sustained motion")
    if whole:
        reasons.append(f"{len(whole)} whole spoken phrase(s)")
    if crowding >= 0.1:
        reasons.append("much of the frame changes: near-lens movement or shake (penalised)")
    if window.cuts_speech:
        reasons.append("cuts a spoken phrase (penalised)")
    if silent.size and float(silent[a:b].mean()) > 0.8:
        reasons.append("silent")
    details = {
        "peak_t": peak.t,
        "onset_t": peak.onset_t,
        "peak_kind": peak.kind,
        "frame_change_p75": round(moved, 4),
        "score_terms": {name: round(value, 6) for name, value in terms.items()},
    }
    return Candidate(window.start, window.end, round(max(score, 0.0), 4), tuple(reasons), details)


def frame_levels(samples: NDArray[np.float32], rate: int, hop_s: float) -> Floats:
    """The level of each `hop_s` frame in dB relative to full scale, floored at -90."""
    hop = max(round(rate * hop_s), 1)
    count = samples.size // hop
    if count == 0:
        return np.zeros(0)
    frames = samples[: count * hop].astype(np.float64).reshape(count, hop)
    return np.asarray(
        np.maximum(10 * np.log10((frames**2).mean(axis=1) + 1e-12), -90.0), dtype=np.float64
    )


def bin_to_steps(values: Floats, hop_s: float, step: float, count: int, how: str) -> Floats:
    """Frame values gathered into the sample grid: sample i covers the step that ends at i*step.

    `how` is "max" or "energy" (the mean power of dB values, back in dB); a step with no frame
    stays at -90 dB.
    """
    index = np.minimum(
        np.ceil((np.arange(values.size) + 1) * hop_s / step - 1e-9).astype(int), count - 1
    )
    index = np.maximum(index, 0)
    if how == "max":
        out = np.full(count, -90.0)
        np.maximum.at(out, index, values)
        return out
    power = np.zeros(count)
    seen = np.zeros(count)
    np.add.at(power, index, 10 ** (values / 10))
    np.add.at(seen, index, 1.0)
    out = np.full(count, -90.0)
    present = seen > 0
    out[present] = 10 * np.log10(power[present] / seen[present] + 1e-12)
    return np.asarray(np.maximum(out, -90.0), dtype=np.float64)


def silence_mask(silences: list[tuple[float, float]], step: float, count: int) -> Floats:
    """1 for each sample whose step lies inside a silence, else 0."""
    mask = np.zeros(count)
    for start, end in silences:
        a = max(int(np.ceil(start / step - 1e-9)), 0)
        b = min(int(np.floor(end / step + 1e-9)) + 1, count)
        mask[a:b] = 1.0
    return mask
