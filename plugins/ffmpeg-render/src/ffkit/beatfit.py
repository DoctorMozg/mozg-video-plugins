"""Fits the windows of a manifest's main line to the beats of a song, in whole frames.

Three moves, none of which adds a shot or a frame of footage the takes do not hold: a cut is
snapped to a beat by lending frames from one take to the other (the film keeps its length, and
what sits elsewhere in each shot keeps its place), the strongest action of a source is landed on
a beat by sliding the shot's window, or, when the handles forbid that, by a bounded constant speed
change. Evidence: an edit on action just before its peak hides the cut (Smith and Henderson 2008),
and shot lengths of finished films vary in a 1/f way (Cutting et al.). Everything else here, the
radii, bonuses, speed bounds and the pace curve, is a heuristic and labelled so in the README."""

from __future__ import annotations

import bisect
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ffkit.beatdefaults import FitOptions
from ffkit.errors import FfkitError
from ffkit.footage import footage_in_seconds
from ffkit.layout import planned_frames, stated_range
from ffkit.manifest import Manifest, Shot, Stem
from ffkit.probe import Prober
from ffkit.songgrid import Scan, SongGrid
from ffkit.timecode import exact_rate, whole_rate

LOG = logging.getLogger(__name__)

# Heuristics, all of them.
SPEED_BOUNDS = (0.8, 1.25)
DOWNBEAT_BONUS = 0.25
HIT_BONUS = 0.15
PACE_WEIGHT = 1.0
LONG_SHOT = 1.5
# Shot lengths in the music's pace: the quietest bars ask for this many times the median shot, and
# the loudest for this many.
SLOWEST, FASTEST = 1.5, 0.6
VARIATION_SIGMA = 0.2
VARIATION_SEED = 227
# A shot this much over what the music asks counts as a place where the music wants more cuts.
OVERLONG = 1.75
LANDING_BONUS_DOWNBEAT = 3.0
LANDING_BONUS_HIT = 6.0


class FitError(FfkitError):
    """The manifest cannot be fitted to the song."""


@dataclass(frozen=True)
class Clip:
    """One main-line shot: where it plays on the timeline and which frames of its file it shows."""

    shot_id: str
    scene_id: str
    file: Path | None
    start: int
    length: int
    seek: int
    source_frames: int | None
    movable: bool
    # The speed the source plays at when a ramp stands in for a shift, 1.0 otherwise.
    speed: float = 1.0
    cuts: tuple[int, ...] = ()
    # Frames a second of the file, which a footage shot counts its range in; None: the timeline's.
    source_rate: float | None = None

    @property
    def end(self) -> int:
        return self.start + self.length

    @property
    def read_end(self) -> int:
        """The frame of the file after the last one this shot reads."""
        return self.seek + round(self.length * self.speed)


@dataclass(frozen=True)
class Move:
    kind: str
    shot_ids: tuple[str, ...]
    frames: float
    text: str


@dataclass
class FitReport:
    moves: list[Move] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"{move.kind}: {move.text}" for move in self.moves]
        out += [f"not done: {text}" for text in self.failures]
        out += [f"note: {text}" for text in self.notes]
        return out


@dataclass(frozen=True)
class Fitted:
    clips: tuple[Clip, ...]
    report: FitReport
    ramps: Mapping[str, float]


class Energy:
    """How loud the song is at a time, from 0 (quietest bars) to 1, one value for each bar."""

    def __init__(self, bar_starts: Sequence[float], levels: Sequence[float]) -> None:
        self._starts = list(bar_starts)
        low, high = np.percentile(levels, [10, 90])
        spread = max(float(high - low), 1e-9)
        self._levels = [min(1.0, max(0.0, (level - low) / spread)) for level in levels]

    def at(self, t: float) -> float:
        index = bisect.bisect_right(self._starts, t) - 1
        return float(self._levels[min(max(index, 0), len(self._levels) - 1)])


def pink_factors(
    count: int, sigma: float = VARIATION_SIGMA, seed: int = VARIATION_SEED
) -> list[float]:
    """A seeded 1/f-like run of multipliers around 1: the spectrum falls as 1/sqrt(f) in power."""
    if count < 1:
        return []
    noise = np.random.default_rng(seed).standard_normal(max(count, 8))
    spectrum = np.fft.rfft(noise)
    scale = np.ones(len(spectrum))
    scale[1:] = 1.0 / np.sqrt(np.arange(1, len(spectrum)))
    walk = np.fft.irfft(spectrum * scale, len(noise))[:count]
    walk = (walk - walk.mean()) / (walk.std() or 1.0)
    return [float(math.exp(sigma * value)) for value in walk]


class BeatFitter:
    """Fits one manifest's main line to a song grid and, where given, the scans of its sources."""

    def __init__(
        self,
        fps: int,
        grid: SongGrid,
        offset_s: float,
        scans: Mapping[Path, Scan],
        energy: Energy | None,
        options: FitOptions | None = None,
    ) -> None:
        self._fps = fps
        self._options = options or FitOptions()
        self._scans = scans
        self._energy = energy
        shift = offset_s * fps
        self._beats = [t * fps + shift for t in grid.beats_s]
        self._downbeats = {round(t * fps + shift) for t in grid.downbeats_s}
        self._hits = {round(t * fps + shift) for t in grid.hits_s}
        self._offset_s = offset_s

    def fit(self, clips: Sequence[Clip]) -> Fitted:
        report = FitReport()
        working = [self._with_cuts(clip) for clip in clips]
        targets = self._targets(working, report)
        self._snap(working, targets, report)
        ramps = self._land(working, report)
        self._pace_report(working, targets, report)
        return Fitted(tuple(working), report, ramps)

    def _with_cuts(self, clip: Clip) -> Clip:
        scan = self._scans.get(clip.file) if clip.file is not None else None
        if scan is None:
            return clip
        return replace(clip, cuts=tuple(round(each * self._fps) for each in scan.cuts))

    def _near(self, frame: float) -> list[float]:
        radius = self._options.within_frames
        low = bisect.bisect_left(self._beats, frame - radius)
        high = bisect.bisect_right(self._beats, frame + radius)
        return self._beats[low:high]

    def _kind(self, frame: int) -> str:
        if frame in self._hits:
            return "hit"
        return "downbeat" if frame in self._downbeats else "beat"

    def _targets(self, clips: Sequence[Clip], report: FitReport) -> list[float | None]:
        """What length the music asks of each shot, in frames, or None when pace is off."""
        if not self._options.pace:
            return [None] * len(clips)
        if self._energy is None:
            report.notes.append(
                "pace: the song's audio was not found or not given (--song), so shot lengths "
                "are not fitted to its energy"
            )
            return [None] * len(clips)
        median = float(np.median([clip.length for clip in clips]))
        factors = pink_factors(len(clips))
        targets: list[float | None] = []
        for clip, factor in zip(clips, factors, strict=True):
            heard = self._energy.at(clip.start / self._fps - self._offset_s)
            base = median * (SLOWEST + (FASTEST - SLOWEST) * heard)
            targets.append(max(self._options.min_shot_frames, base * factor))
        return targets

    # -- snapping -------------------------------------------------------------------------

    def _snap(self, clips: list[Clip], targets: Sequence[float | None], report: FitReport) -> None:
        median = float(np.median([clip.length for clip in clips])) if clips else 0.0
        for index in range(len(clips) - 1):
            first, second = clips[index], clips[index + 1]
            joint = f"{first.shot_id}>{second.shot_id}"
            if not (first.movable and second.movable):
                side = first if not first.movable else second
                report.failures.append(
                    f"cut {joint} stays at frame {second.start}: {side.shot_id} has no source "
                    "frames to lend (a title, hold, gap or still)"
                )
                continue
            choice = self._choose_cut(first, second, targets[index], median, joint, report)
            if choice is None:
                continue
            frame, kind = choice
            delta = frame - second.start
            moved_first = replace(first, length=first.length + delta)
            moved_second = replace(
                second,
                start=second.start + delta,
                seek=second.seek + delta,
                length=second.length - delta,
            )
            clips[index], clips[index + 1] = moved_first, moved_second
            if delta == 0:
                report.moves.append(
                    Move(
                        "snap",
                        (first.shot_id, second.shot_id),
                        0,
                        f"cut {joint} already on a {kind}",
                    )
                )
            else:
                report.moves.append(
                    Move(
                        "snap",
                        (first.shot_id, second.shot_id),
                        delta,
                        f"cut {joint} moved {delta:+d} frame(s) to frame {frame}, a {kind}",
                    )
                )

    def _choose_cut(
        self,
        first: Clip,
        second: Clip,
        target: float | None,
        median: float,
        joint: str,
        report: FitReport,
    ) -> tuple[int, str] | None:
        cut = second.start
        radius = self._options.within_frames
        beats = self._near(cut)
        if not beats:
            ahead = [b for b in self._beats if b >= cut - radius]
            gap = round(min(self._beats, key=lambda b: abs(b - cut)) - cut) if self._beats else None
            near = (
                f"; the nearest beat is {gap:+d} frames away" if gap is not None and ahead else ""
            )
            report.failures.append(
                f"cut {joint} stays at frame {cut}: no beat within ±{radius} frames{near}"
            )
            return None
        long_or_new = second.length >= LONG_SHOT * median or first.scene_id != second.scene_id
        scored: list[tuple[float, int, str]] = []
        refusal = ""
        for beat in beats:
            frame = round(beat)
            why = self._cannot_move(first, second, frame - cut)
            if why:
                refusal = refusal or why
                continue
            kind = self._kind(frame)
            score = abs(frame - cut) / radius
            if long_or_new and kind in ("downbeat", "hit"):
                score -= DOWNBEAT_BONUS
            if kind == "hit":
                score -= HIT_BONUS
            if target is not None:
                score += PACE_WEIGHT * abs(math.log((frame - first.start) / target))
            scored.append((score, frame, kind))
        if not scored:
            report.failures.append(f"cut {joint} stays at frame {cut}: {refusal}")
            return None
        _, frame, kind = min(scored)
        return frame, kind

    def _cannot_move(self, first: Clip, second: Clip, delta: int) -> str:
        """Why the cut between two clips cannot move by `delta` frames, or an empty text."""
        minimum = self._options.min_shot_frames
        if first.length + delta < minimum or second.length - delta < minimum:
            return f"a shot would be shorter than {minimum} frames"
        if delta > 0:
            tail = None if first.source_frames is None else first.source_frames - first.read_end
            if first.speed != 1.0:
                return f"{first.shot_id} is retimed"
            if tail is not None and delta > tail:
                held = max(tail, 0)
                return f"{first.shot_id} holds {held} frame(s) past its window, {delta} are needed"
            if any(first.read_end < c <= first.read_end + delta for c in first.cuts):
                return f"the frames {first.shot_id} would gain cross a cut of its source"
        elif delta < 0:
            if second.speed != 1.0:
                return f"{second.shot_id} is retimed"
            if -delta > second.seek:
                return (
                    f"{second.shot_id} holds {second.seek} frame(s) before its window, "
                    f"{-delta} are needed"
                )
            if any(second.seek + delta < c <= second.seek for c in second.cuts):
                return f"the frames {second.shot_id} would gain cross a cut of its source"
        return ""

    # -- landing action -------------------------------------------------------------------

    def _land(self, clips: list[Clip], report: FitReport) -> dict[str, float]:
        ramps: dict[str, float] = {}
        for index, clip in enumerate(clips):
            scan = self._scans.get(clip.file) if clip.file is not None else None
            if scan is None or not clip.movable or not scan.peaks:
                continue
            window = (clip.seek / self._fps, clip.read_end / self._fps)
            inside = [p for p in scan.peaks if window[0] <= p.t < window[1]]
            if not inside:
                report.notes.append(
                    f"{clip.shot_id}: no scan peak inside its window, nothing to land"
                )
                continue
            peak = max(inside, key=lambda p: p.strength)
            landed = self._land_one(clip, peak.t * self._fps, peak.onset_t * self._fps, report)
            if landed is None:
                continue
            clips[index], ramp = landed
            if ramp is not None:
                ramps[clip.shot_id] = ramp
        return ramps

    def _land_one(
        self, clip: Clip, peak: float, onset: float, report: FitReport
    ) -> tuple[Clip, float | None] | None:
        where = peak - clip.seek
        if where / self._fps < self._options.near_start_s and self._on_beat(clip.start):
            wanted = round(onset) - self._options.cut_lead_frames
            shifted = self._shifted(clip, wanted - clip.seek)
            if shifted is None:
                report.failures.append(
                    f"{clip.shot_id}: the action starts {where / self._fps:.2f} s into the shot "
                    "and "
                    "the take lacks the frames to open on it"
                )
                return None
            report.moves.append(
                Move(
                    "cut on action",
                    (clip.shot_id,),
                    wanted - clip.seek,
                    f"{clip.shot_id} window moved {wanted - clip.seek:+d} frame(s): the action "
                    "starts "
                    f"{self._options.cut_lead_frames} frame(s) after the cut on frame {clip.start}",
                )
            )
            return shifted, None
        peak_frame = clip.start + where / clip.speed
        beat = self._landing_beat(clip, peak_frame)
        if beat is None:
            report.failures.append(
                f"{clip.shot_id}: no beat inside the shot within {self._options.land_frames} "
                "frames of its peak to land it on"
            )
            return None
        frame, kind = beat
        gap = frame - peak_frame
        if round(gap) == 0:
            report.notes.append(f"{clip.shot_id}: its peak already sits within a frame of a {kind}")
            return None
        shifted = self._shifted(clip, round(-gap))
        if shifted is not None:
            report.moves.append(
                Move(
                    "land",
                    (clip.shot_id,),
                    gap,
                    f"{clip.shot_id} window slid {round(-gap):+d} frame(s): its peak lands on "
                    f"a {kind} "
                    f"(frame {frame}, was {gap:+.1f} off)",
                )
            )
            return shifted, None
        ramped = self._ramped(clip, peak, frame)
        if ramped is not None:
            report.moves.append(
                Move(
                    "ramp",
                    (clip.shot_id,),
                    gap,
                    f"{clip.shot_id} plays at {ramped[1]:.3f}x so that its peak lands on a {kind} "
                    f"(frame {frame}); the handles allowed no slide of {round(-gap):+d} frame(s)",
                )
            )
            return ramped
        report.failures.append(
            f"{clip.shot_id}: its peak is {gap:+.1f} frame(s) from a {kind}; the take's "
            "handles allow "
            f"no slide and a speed within {SPEED_BOUNDS[0]}x to {SPEED_BOUNDS[1]}x does not land it"
        )
        return None

    def _on_beat(self, frame: int) -> bool:
        return any(abs(b - frame) <= 1 for b in self._near(frame))

    def _landing_beat(self, clip: Clip, peak_frame: float) -> tuple[int, str] | None:
        """The beat inside the shot that suits the peak best: near it, and a downbeat or hit when
        that costs little."""
        best: tuple[float, int, str] | None = None
        low = bisect.bisect_left(self._beats, clip.start)
        high = bisect.bisect_left(self._beats, clip.end)
        for beat in self._beats[low:high]:
            frame = round(beat)
            kind = self._kind(frame)
            if abs(frame - peak_frame) > self._options.land_frames:
                continue
            cost = abs(frame - peak_frame)
            cost -= (
                LANDING_BONUS_HIT
                if kind == "hit"
                else LANDING_BONUS_DOWNBEAT
                if kind == "downbeat"
                else 0
            )
            if best is None or cost < best[0]:
                best = (cost, frame, kind)
        return None if best is None else (best[1], best[2])

    def _shifted(self, clip: Clip, by: int) -> Clip | None:
        """The clip with its window `by` frames later in the file, or None when the take cannot."""
        if clip.speed != 1.0:
            return None
        seek, end = clip.seek + by, clip.seek + by + clip.length
        if seek < 0 or (clip.source_frames is not None and end > clip.source_frames):
            return None
        if self._new_cut(clip, seek, end):
            return None
        return replace(clip, seek=seek)

    @staticmethod
    def _new_cut(clip: Clip, seek: int, end: int) -> bool:
        before = {c for c in clip.cuts if clip.seek < c < clip.read_end}
        return any(seek < c < end and c not in before for c in clip.cuts)

    def _ramped(self, clip: Clip, peak: float, frame: int) -> tuple[Clip, float] | None:
        """The clip at a constant speed that puts the source frame `peak` on timeline `frame`,
        reading from the same first frame, or None outside the bounds or the take."""
        run = frame - clip.start
        if run <= 0:
            return None
        speed = (peak - clip.seek) / run
        if not SPEED_BOUNDS[0] <= speed <= SPEED_BOUNDS[1]:
            return None
        speed = round(speed, 4)
        end = clip.seek + round(clip.length * speed)
        if clip.source_frames is not None and end > clip.source_frames:
            return None
        if self._new_cut(clip, clip.seek, end):
            return None
        return replace(clip, speed=speed), speed

    # -- pace -----------------------------------------------------------------------------

    def _pace_report(
        self, clips: Sequence[Clip], targets: Sequence[float | None], report: FitReport
    ) -> None:
        if all(target is None for target in targets):
            return
        extra = 0
        long_ones = []
        for clip, target in zip(clips, targets, strict=True):
            if target is None:
                continue
            if clip.length > OVERLONG * target:
                wanted = max(1, round(clip.length / target) - 1)
                extra += wanted
                long_ones.append(
                    f"{clip.shot_id} ({clip.length / self._fps:.2f} s, the music asks for about "
                    f"{target / self._fps:.2f} s)"
                )
        if long_ones:
            report.notes.append(
                f"pace: the music asks for about {extra} more cut(s) than the footage was "
                "given, in "
                f"{', '.join(long_ones)}; no shot is invented, so plan more windows for these"
            )
        lengths = [clip.length / self._fps for clip in clips]
        report.notes.append(
            f"pace: {len(clips)} shot(s), lengths {min(lengths):.2f} to {max(lengths):.2f} s, "
            f"the pace curve and its 1/f-like variation are heuristics"
        )


def clips_of(manifest: Manifest, prober: Prober) -> list[Clip]:
    """The main line as clips: a shot is movable when it is a usable footage or generated take
    whose file's length is known."""
    fps = whole_rate(manifest.project.fps)
    timeline_rate = exact_rate(manifest.project.fps)
    manifest = footage_in_seconds(manifest, lambda shot: prober.probe(_file(shot)))
    clips: list[Clip] = []
    cursor = 0
    for shot in manifest.main_line:
        if shot.fallback == "skip" and shot.criticality != "must" and not shot.usable:
            continue
        length = planned_frames(shot, fps, timeline_rate)
        stated = stated_range(shot, fps)
        seek = 0 if stated is None else stated[0]
        total: int | None = None
        rate: float | None = None
        movable = False
        if shot.usable and shot.origin in ("footage", "generated") and shot.file is not None:
            facts = prober.probe(shot.file)
            if facts.duration_s is not None and not facts.is_image:
                total = math.floor(facts.duration_s * fps + 1e-6)
                movable = True
                rate = None if facts.fps is None else float(facts.fps)
        clips.append(
            Clip(
                shot.shot_id,
                shot.scene_id,
                shot.file,
                cursor,
                length,
                seek,
                total,
                movable,
                source_rate=rate,
            )
        )
        cursor += length
    return clips


def _file(shot: Shot) -> Path:
    assert shot.file is not None
    return shot.file


def song_offset(manifest: Manifest) -> tuple[float, str]:
    """Where the song's second 0 falls on the timeline: from the manifest's one music stem that
    is placed on the timeline, else 0 with a note on why."""
    stems: list[Stem] = [
        stem
        for stem in manifest.stems
        if stem.kind == "music" and stem.shot_id is None and not stem.is_bed and not stem.lip_sync
    ]
    if len(stems) == 1:
        stem = stems[0]
        return stem.offset_s - stem.lead_s, f"from music stem {stem.stem_id}"
    return 0.0, f"the manifest has {len(stems)} placed music stems, so the song starts at 0"


def bar_energy(
    samples: Sequence[float] | NDArray[np.float64], rate: int, downbeats_s: Sequence[float]
) -> Energy:
    """Loudness of each bar of the song in dB, as the Energy of the song."""
    sound = np.asarray(samples, dtype=np.float64)
    edges = [*downbeats_s, len(sound) / rate]
    starts: list[float] = []
    levels: list[float] = []
    for first, last in pairwise(edges):
        piece = sound[int(first * rate) : int(last * rate)]
        if len(piece):
            starts.append(first)
            levels.append(20 * math.log10(float(np.sqrt(np.mean(piece**2))) + 1e-9))
    if len(levels) < 2:
        raise FitError("the song holds fewer than two bars, too little to read its energy from")
    starts[0] = 0.0
    return Energy(starts, levels)


def rewrite_document(
    document: dict[str, Any], before: Sequence[Clip], after: Sequence[Clip], fps: int
) -> list[str]:
    """Writes the windows of the changed clips into the manifest document; the ids of the shots
    changed. Seconds are written for in_s and out_s, frames for source_in_frame and
    source_out_frame, whichever the shot already states, else seconds."""
    entries = {str(entry.get("shot_id")): entry for entry in document.get("shots", [])}
    changed: list[str] = []
    for old, new in zip(before, after, strict=True):
        if (old.seek, old.length) == (new.seek, new.length):
            continue
        entry = entries[new.shot_id]
        stated_frames = "source_in_frame" in entry and "source_out_frame" in entry
        stated_seconds = "in_s" in entry and "out_s" in entry
        if stated_frames:
            # Frames of the clip at its own rate, as the contract counts them.
            rate = new.source_rate or fps
            entry["source_in_frame"] = round(new.seek / fps * rate)
            entry["source_out_frame"] = round((new.seek + new.length) / fps * rate)
        if stated_seconds or not stated_frames:
            entry["in_s"] = round(new.seek / fps, 6)
            entry["out_s"] = round((new.seek + new.length) / fps, 6)
        entry["planned_s"] = round(new.length / fps, 6)
        changed.append(new.shot_id)
    return changed


def retime_selection(ramps: Mapping[str, float]) -> dict[str, object]:
    """The effects file that plays each ramped shot at its constant speed."""
    return {
        shot_id: {"effect": "speed-ramp", "retime": [[1.0, speed]]}
        for shot_id, speed in ramps.items()
    }
