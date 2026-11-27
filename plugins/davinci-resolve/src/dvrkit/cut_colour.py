"""Colour continuity across the cuts of a master: at each cut inside a scene, and at each joint
where a shot continues from another, the grade of the last half second of the first shot against
the first half second of the next, each side read as the master over the frames of its own take
that the plan shows there; a shot off the key shot of its scene, else its longest shot, gets a
CDL proposal. Report only: the limits are measured on one film, UNTESTED beyond it."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from dvrkit.cdl_propose import DARKEST, Triple, hero_of, hero_role, proposal, scenes
from dvrkit.conform_apply import load_plan
from dvrkit.conform_inputs import load_json
from dvrkit.conform_model import ConformPlan
from dvrkit.cut_frames import (
    RATE_TOLERANCE,
    FrameSource,
    Layer,
    PlannedPictures,
    analysis_size,
    rate_problem,
    take_shape,
)
from dvrkit.deliver import MediaFacts
from dvrkit.errors import ResolveError
from dvrkit.master_frames import FfmpegFrames, Rgb, Shape
from dvrkit.picture_metrics import lab, luma, saturation
from dvrkit.probe_rules import QcFinding

LOG = logging.getLogger(__name__)

WINDOW_S = 0.5
# Colour is read on a smaller picture than the cut frames: its numbers are averages.
COLOUR_SIDE = 480
# Two shots of a scene this far apart get a CDL proposal (UNTESTED).
DELTA_E_LIMIT = 5.0
# A step of the median luma, in code values of 0-255, at a joint against the takes and between a
# shot and its hero. A relative step fired on dark pictures that moved by 4-10 code values; on one
# film (2026-11-05) clean joints stepped 0-1 against their takes. UNTESTED beyond that film.
LUMA_STEP_LIMIT = 5
# A change of the balance of R, G and B at a joint, against the takes: each channel's step of the
# master-over-take gain, less the mean step of the three. On that film clean joints stayed under
# 0.007 and casts of 1.1/1/0.9 and 1.25/1/0.8 read 0.10 and 0.22. UNTESTED beyond that film.
CAST_LIMIT = 0.05
SATURATION_STEPS = 100
# Frames read across each shot of a scene for its CDL proposal (UNTESTED).
SHOT_SAMPLES = 12

JointKind = Literal["cut", "continuity"]


@dataclass(frozen=True)
class ColourStats:
    """One window of frames: Lab mean and spread, luma percentiles on 0-255, saturation P90."""

    frames: int
    lab_mean: tuple[float, float, float]
    lab_spread: tuple[float, float, float]
    luma_p5: int
    luma_p50: int
    luma_p95: int
    saturation_p90: float
    # Mean code values of R, G and B on 0-1, which a CDL slope scales.
    rgb_mean: Triple


def _percentile(counts: NDArray[np.int64], share: float) -> int:
    """The lowest bin whose running count reaches `share` of all."""
    return int(np.searchsorted(np.cumsum(counts), share * counts.sum()))


@dataclass
class WindowColour:
    """Gathers a window frame by frame, so that no picture is kept."""

    frames: int = 0
    _sum: NDArray[np.float64] = field(default_factory=lambda: np.zeros(3))
    _squares: NDArray[np.float64] = field(default_factory=lambda: np.zeros(3))
    _pixels: int = 0
    _rgb: NDArray[np.float64] = field(default_factory=lambda: np.zeros(3))
    _luma: NDArray[np.int64] = field(default_factory=lambda: np.zeros(256, np.int64))
    _saturation: NDArray[np.int64] = field(
        default_factory=lambda: np.zeros(SATURATION_STEPS + 1, np.int64)
    )

    def add(self, picture: Rgb) -> None:
        values = lab(picture)
        self._sum += values.sum(axis=0)
        self._squares += (values**2).sum(axis=0)
        self._pixels += len(values)
        self._rgb += picture.reshape(-1, 3).sum(axis=0, dtype=np.float64) / 255
        levels = np.clip(np.rint(luma(picture)), 0, 255).astype(np.int64).reshape(-1)
        self._luma += np.bincount(levels, minlength=256)
        steps = np.rint(saturation(picture) * SATURATION_STEPS).astype(np.int64).reshape(-1)
        self._saturation += np.bincount(steps, minlength=SATURATION_STEPS + 1)
        self.frames += 1

    def stats(self) -> ColourStats:
        if not self._pixels:
            raise ValueError("a window without a frame has no colour")
        mean = self._sum / self._pixels
        rgb = self._rgb / self._pixels
        spread = np.sqrt(np.maximum(self._squares / self._pixels - mean**2, 0.0))
        return ColourStats(
            frames=self.frames,
            lab_mean=(float(mean[0]), float(mean[1]), float(mean[2])),
            lab_spread=(float(spread[0]), float(spread[1]), float(spread[2])),
            luma_p5=_percentile(self._luma, 0.05),
            luma_p50=_percentile(self._luma, 0.50),
            luma_p95=_percentile(self._luma, 0.95),
            saturation_p90=_percentile(self._saturation, 0.90) / SATURATION_STEPS,
            rgb_mean=(float(rgb[0]), float(rgb[1]), float(rgb[2])),
        )


def delta_e2000(one: Sequence[float], other: Sequence[float]) -> float:
    """CIEDE2000 between two Lab colours, as Sharma, Wu and Dalal (2005) give it."""
    l1, a1, b1 = one
    l2, a2, b2 = other
    mean_c = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(mean_c**7 / (mean_c**7 + 25**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if c2p else 0.0
    dh = 0.0
    if c1p and c2p:
        dh = h2p - h1p
        dh -= 360 * (dh > 180)
        dh += 360 * (dh < -180)
    dl, dc = l2 - l1, c2p - c1p
    dhue = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))
    mean_l, mean_cp = (l1 + l2) / 2, (c1p + c2p) / 2
    mean_h = h1p + h2p
    if c1p and c2p:
        mean_h = (h1p + h2p) / 2
        if abs(h1p - h2p) > 180:
            mean_h += 180 if h1p + h2p < 360 else -180
    t = (
        1
        - 0.17 * math.cos(math.radians(mean_h - 30))
        + 0.24 * math.cos(math.radians(2 * mean_h))
        + 0.32 * math.cos(math.radians(3 * mean_h + 6))
        - 0.20 * math.cos(math.radians(4 * mean_h - 63))
    )
    rotation = 30 * math.exp(-(((mean_h - 275) / 25) ** 2))
    rc = 2 * math.sqrt(mean_cp**7 / (mean_cp**7 + 25**7))
    sl = 1 + 0.015 * (mean_l - 50) ** 2 / math.sqrt(20 + (mean_l - 50) ** 2)
    sc = 1 + 0.045 * mean_cp
    sh = 1 + 0.015 * mean_cp * t
    rt = -math.sin(math.radians(2 * rotation)) * rc
    return math.sqrt(
        (dl / sl) ** 2 + (dc / sc) ** 2 + (dhue / sh) ** 2 + rt * (dc / sc) * (dhue / sh)
    )


@dataclass(frozen=True)
class Joint:
    """Two shots whose colour should run on: the master frames that show each."""

    kind: JointKind
    before: Layer
    after: Layer
    before_frames: tuple[int, ...]
    after_frames: tuple[int, ...]

    @property
    def name(self) -> str:
        before, after = self.before.shot_id, self.after.shot_id
        if self.kind == "continuity":
            return f"joint {after} continues from {before}"
        at, scene = self.after.start_frame, self.after.scene_id
        return f"cut {before} to {after} at frame {at}, scene {scene}"


def joints(
    pictures: PlannedPictures, continuity: Iterable[tuple[str, str]], window: int
) -> tuple[list[Joint], list[QcFinding]]:
    """The in-scene cuts on V1 and the continuity joints (from, to), each with the frames where
    its shot is on top, past any dissolve; a joint with no such frame is noted."""
    shots = {layer.shot_id: layer for layer in pictures.shots}
    pairs: list[tuple[JointKind, Layer, Layer]] = [
        ("cut", before, after)
        for before, after in zip(pictures.shots, pictures.shots[1:], strict=False)
        if before.end_frame == after.start_frame and before.scene_id == after.scene_id
    ]
    notes: list[QcFinding] = []
    for source, shot in continuity:
        if source not in shots or shot not in shots:
            missing = source if source not in shots else shot
            notes.append(
                _warn(
                    "cut_colour_not_judged",
                    f"shot {shot} continues from shot {source}, but shot {missing} has no "
                    "picture in the plan",
                )
            )
        elif not any(p[1].shot_id == source and p[2].shot_id == shot for p in pairs):
            pairs.append(("continuity", shots[source], shots[shot]))
    found: list[Joint] = []
    for kind, before, after in pairs:
        tail = range(max(before.start_frame, before.end_frame - window), before.end_frame)
        head = range(after.start_frame, min(after.end_frame, after.start_frame + window))
        joint = Joint(
            kind, before, after, _showing(pictures, before, tail), _showing(pictures, after, head)
        )
        if joint.before_frames and joint.after_frames:
            found.append(joint)
        else:
            notes.append(
                _warn("cut_colour_not_judged", f"{joint.name}: a side has no frame of its own shot")
            )
    return found, notes


def _showing(pictures: PlannedPictures, layer: Layer, frames: range) -> tuple[int, ...]:
    return tuple(f for f in frames if pictures.top(f) == layer and not pictures.mixes(f, layer))


def _spread(frames: Sequence[int], count: int) -> tuple[int, ...]:
    """At most `count` of the frames, spread evenly from the first."""
    if len(frames) <= count:
        return tuple(frames)
    return tuple(frames[index * len(frames) // count] for index in range(count))


def difference(before: ColourStats, after: ColourStats) -> tuple[float, int] | None:
    """ΔE2000 of the Lab means and the step of the median luma, when either is over its limit;
    None when the colour runs on."""
    delta = delta_e2000(before.lab_mean, after.lab_mean)
    step = after.luma_p50 - before.luma_p50
    if delta <= DELTA_E_LIMIT and abs(step) <= LUMA_STEP_LIMIT:
        return None
    return delta, step


@dataclass(frozen=True)
class Graded:
    """One side of a joint on the master, and the frames of its take that the plan shows there."""

    master: ColourStats
    take: ColourStats

    @property
    def gain(self) -> Triple | None:
        """The master's mean of each channel over the take's; None when one is too dark."""
        if min(*self.master.rgb_mean, *self.take.rgb_mean) < DARKEST:
            return None
        red, green, blue = (
            m / t for m, t in zip(self.master.rgb_mean, self.take.rgb_mean, strict=True)
        )
        return red, green, blue

    @property
    def lift(self) -> int:
        """The master's median luma over the take's, in code values."""
        return self.master.luma_p50 - self.take.luma_p50


def judge_joint(joint: Joint, before: Graded | str, after: Graded | str) -> list[QcFinding]:
    """A joint whose grade changes: the balance of the master-over-take gains moves over
    CAST_LIMIT, or the median luma against the takes steps over LUMA_STEP_LIMIT. A side whose take
    cannot be read, or that is too dark for a gain, is noted as not judged."""
    if isinstance(before, str) or isinstance(after, str):
        layer, why = (joint.before, before) if isinstance(before, str) else (joint.after, after)
        return [
            _warn(
                "cut_colour_not_judged",
                f"{joint.name}: cannot tell the grade of {layer.name}: {why}",
            )
        ]
    first, second = before.gain, after.gain
    if first is None or second is None:
        dark = f"a channel mean is under {DARKEST:g} of full scale"
        return [_warn("cut_colour_not_judged", f"{joint.name}: cannot tell the grade: {dark}")]
    steps = [one / other - 1 for one, other in zip(second, first, strict=True)]
    balance = max(abs(step - sum(steps) / 3) for step in steps)
    lift = after.lift - before.lift
    if balance <= CAST_LIMIT and abs(lift) <= LUMA_STEP_LIMIT:
        return []
    shown = [" ".join(f"{one:.3f}" for one in gain) for gain in (first, second)]
    on_master = delta_e2000(before.master.lab_mean, after.master.lab_mean)
    in_takes = delta_e2000(before.take.lab_mean, after.take.lab_mean)
    return [
        _warn(
            "cut_colour_jump",
            f"{joint.name}: the grade changes: R G B of the master over its take {shown[0]} "
            f"before, {shown[1]} after, a cast of {balance:.1%} (limit {CAST_LIMIT:.0%}); median "
            f"luma {before.lift:+d} to {after.lift:+d} code values over the take ({lift:+d}, limit "
            f"{LUMA_STEP_LIMIT}); ΔE2000 between the sides {on_master:.1f} on the master, "
            f"{in_takes:.1f} in the takes",
        )
    ]


def _warn(code: str, message: str) -> QcFinding:
    LOG.info("cut colour: %s: %s", code, message)
    return QcFinding("warn", code, message)


class CutColour:
    """Judges colour continuity at the cuts and joints of a master built from a conform plan, each
    side against its own take."""

    def __init__(
        self,
        plan: ConformPlan,
        reader: FrameSource,
        continuity: Sequence[tuple[str, str]] = (),
        notes: Sequence[QcFinding] = (),
    ) -> None:
        if not isinstance(plan, ConformPlan):
            raise ValueError(f"the plan must be a ConformPlan, got {plan!r}")
        if not callable(getattr(reader, "frames", None)):
            raise ValueError(f"the reader must have frames, got {reader!r}")
        self._plan = plan
        self._reader = reader
        self._continuity = tuple(continuity)
        self._notes = list(notes)
        self._media = {media.key: media for media in plan.media}

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]:
        rate = self._plan.project.timeline_fps
        if abs(facts.fps - rate) > RATE_TOLERANCE:
            note = f"the master runs at {facts.fps:g} fps and the plan at {rate}: no joint judged"
            return [*self._notes, _warn("cut_colour_not_judged", note)]
        window = max(1, round(WINDOW_S * rate))
        pictures = PlannedPictures(self._plan)
        found, notes = joints(pictures, self._continuity, window)
        sampled = {
            layer.shot_id: _spread(
                _showing(pictures, layer, range(layer.start_frame, layer.end_frame)), SHOT_SAMPLES
            )
            for layers in scenes(pictures.shots).values()
            for layer in layers
        }
        LOG.info("%d joint(s) and %d shot(s) to read for colour", len(found), len(sampled))
        if not found and not sampled:
            return [*self._notes, *notes]
        windows: dict[int, list[WindowColour]] = {}
        gathered = [(joint, WindowColour(), WindowColour()) for joint in found]
        shots = {shot_id: WindowColour() for shot_id in sampled}
        sides = [
            (numbers, into)
            for joint, before, after in gathered
            for numbers, into in ((joint.before_frames, before), (joint.after_frames, after))
        ]
        sides += [(sampled[shot_id], into) for shot_id, into in shots.items()]
        for numbers, into in sides:
            for number in numbers:
                windows.setdefault(number, []).append(into)
        width, height = analysis_size(facts.width, facts.height, COLOUR_SIDE)
        shape = Shape(width, height, f"scale={width}:{height}:flags=area")
        with self._reader.frames(path, shape, sorted(windows)) as frames:
            for number, picture in frames:
                for into in windows[number]:
                    into.add(picture)
        takes = self._takes(found, (facts.width, facts.height))
        judged = [
            finding
            for (joint, before, after), (take_before, take_after) in zip(
                gathered, takes, strict=True
            )
            for finding in judge_joint(
                joint, _graded(before, take_before), _graded(after, take_after)
            )
        ]
        return [*self._notes, *notes, *judged, *_proposals(pictures, shots)]

    def _takes(
        self, found: Sequence[Joint], master: tuple[int, int]
    ) -> list[tuple[WindowColour | str, WindowColour | str]]:
        """Each joint's sides in the frames of their takes the plan shows there, read once per
        file; a text says why a side's take cannot be read."""
        sides: list[tuple[Layer, tuple[int, ...]]] = [
            side
            for joint in found
            for side in ((joint.before, joint.before_frames), (joint.after, joint.after_frames))
        ]
        read: list[WindowColour | str] = []
        wanted: dict[str, dict[int, list[WindowColour]]] = {}
        for layer, shown in sides:
            media = self._media.get(layer.media_key)
            problem = (
                "the plan lists no file for it"
                if media is None
                else rate_problem(media, self._plan.project.timeline_fps)
            )
            if problem is not None:
                read.append(problem)
                continue
            into = WindowColour()
            for frame in shown:
                number = layer.source_in + frame - layer.start_frame
                wanted.setdefault(layer.media_key, {}).setdefault(number, []).append(into)
            read.append(into)
        failed: dict[str, str] = {}
        for key, numbers in wanted.items():
            media = self._media[key]
            shape = take_shape(media, master, self._plan.project.fit, COLOUR_SIDE)
            if isinstance(shape, str):
                failed[key] = shape
                continue
            with self._reader.frames(Path(media.path), shape, sorted(numbers)) as frames:
                for number, picture in frames:
                    for into in numbers[number]:
                        into.add(picture)
        LOG.info("colour: %d take file(s) read for %d joint side(s)", len(wanted), len(sides))
        resolved = [
            failed.get(layer.media_key, side) if isinstance(side, WindowColour) else side
            for (layer, _), side in zip(sides, read, strict=True)
        ]
        return list(zip(resolved[::2], resolved[1::2], strict=True))


def _graded(master: WindowColour, take: WindowColour | str) -> Graded | str:
    if isinstance(take, str):
        return take
    if not take.frames:
        return "its file holds none of the frames the plan shows there"
    return Graded(master.stats(), take.stats())


def _proposals(pictures: PlannedPictures, shots: dict[str, WindowColour]) -> list[QcFinding]:
    """A CDL for each shot off the hero of its scene, its key shot or else its longest; shots
    fully covered, or whose slope is about 1, are left."""
    found: list[QcFinding] = []
    for scene, layers in scenes(pictures.shots).items():
        hero = hero_of(layers)
        if not shots[hero.shot_id].frames:
            why = f"scene {scene}: its {hero_role(hero)} {hero.shot_id} shows no frame of its own"
            found.append(_warn("cut_colour_no_cdl", why))
            continue
        target = shots[hero.shot_id].stats()
        for layer in layers:
            if layer is hero or not shots[layer.shot_id].frames:
                continue
            stats = shots[layer.shot_id].stats()
            off = difference(target, stats)
            if off is None:
                continue
            delta, _ = off
            why = f"ΔE2000 {delta:.1f} and luma P50 {stats.luma_p50} to {target.luma_p50}"
            clip = pictures.shots.index(layer) + 1
            means = (stats.rgb_mean, target.rgb_mean)
            proposed = proposal(layer, clip, hero, means, why)
            if proposed is not None:
                found.append(proposed)
    return found


def continuity_of(plan: ConformPlan) -> tuple[list[tuple[str, str]], list[QcFinding]]:
    """The (from, to) shots of the manifest the plan was made from; a manifest that cannot be
    read, or changed since, is noted and gives none."""
    reference = plan.manifest
    try:
        loaded = load_json(Path(reference.path), "the manifest")
    except ResolveError as error:
        return [], [_warn("cut_colour_not_judged", f"continuity joints are not judged: {error}")]
    if loaded.sha256 != reference.sha256:
        why = f"{reference.path} changed since the plan was made"
        return [], [_warn("cut_colour_not_judged", f"continuity joints are not judged: {why}")]
    shots = loaded.document.get("shots") if isinstance(loaded.document, dict) else None
    pairs = [
        (shot["continuity_from"], shot["shot_id"])
        for shot in shots or []
        if isinstance(shot, dict)
        and isinstance(shot.get("continuity_from"), str)
        and isinstance(shot.get("shot_id"), str)
    ]
    return pairs, []


def load_cut_colour(plan: Path) -> CutColour:
    """The colour check of a run; the plan and its manifest are read before anything renders."""
    loaded = load_plan(plan).plan
    pairs, notes = continuity_of(loaded)
    return CutColour(loaded, FfmpegFrames(), pairs, notes)
