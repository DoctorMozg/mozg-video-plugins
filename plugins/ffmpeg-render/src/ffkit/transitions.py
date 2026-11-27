"""`ffkit transitions suggest`: reads the frames around each cut of a reel edit and proposes, per
the decision table of ff-montage, a hard cut or a designed transition. It never edits the reel.

Every threshold in `Settings` is a heuristic: none was measured on real footage, and the proposals
are for a person to review, not to apply blindly."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ffkit.colour import delta_e
from ffkit.errors import FfkitError
from ffkit.plan import AudioPart, Piece, RenderPlan
from ffkit.reframe import need
from ffkit.sampling import FrameSampler
from ffkit.scopes import DELTA_E_WARN
from ffkit.songgrid import SongGrid

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

    Frames = NDArray[np.uint8]
    Mask = NDArray[np.bool_]

SCHEMA = "ffkit-transitions/1"
LOUD = ("flash", "whip-left", "whip-right", "zoom-punch", "glitch")
SIDE = 128
# Phase-correlation peak below which a frame pair is taken as showing no shift.
MIN_RESPONSE = 0.1


@dataclass(frozen=True)
class Settings:
    """Heuristic thresholds, all UNTESTED on real footage; every one can be set on the command
    line."""

    window_frames: int = 8
    # Mean CIELAB lightness (0-100) change across the cut that counts as a big brightness change.
    lightness_jump: float = 25.0
    # CIELAB distance (CIE76) between the mean colours of the two frames at the cut that counts as
    # a colour jump; the value of the `colour_jump` warning of the scopes, measured on two reels
    # only and UNTESTED on other footage.
    colour_jump: float = DELTA_E_WARN
    # Incoming over outgoing subject size, the edit's zoom included.
    zoom_ratio: float = 1.3
    # Subject centres (share of the frame diagonal) and motion directions that agree for a match.
    match_distance: float = 0.15
    match_angle_deg: float = 30.0
    # Mean flow, in frame widths per frame, below which a side counts as still.
    still_flow: float = 0.004
    # A whip side moves at least this fast, in frame widths per frame...
    whip_flow: float = 0.05
    # ...and its frames at the cut are at most this share as sharp as the far ones.
    whip_sharpness: float = 0.6
    # Designed transitions allowed per this many seconds, and uses of each loud effect.
    seconds_per_transition: float = 10.0
    loud_uses: int = 3


@dataclass
class Features:
    lightness_out: float
    lightness_in: float
    scale_ratio: float
    centre_distance: float
    # Mean flow of the whole frame (for a whip) and of the subject mask (for a match).
    flow_out: tuple[float, float]
    flow_in: tuple[float, float]
    subject_out: tuple[float, float]
    subject_in: tuple[float, float]
    sharp_out: float
    sharp_in: float
    colour_delta: float = 0.0


@dataclass
class Suggestion:
    cut: int
    before: str
    after: str
    frame: int
    proposal: str
    effect: str | None
    score: float
    reasons: list[str]
    features: Features | None = None
    beat_offset_frames: float | None = None
    alternatives: list[str] = field(default_factory=list)


def _angle_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    dot = a[0] * b[0] + a[1] * b[1]
    norm = math.hypot(*a) * math.hypot(*b)
    return math.degrees(math.acos(max(-1.0, min(1.0, dot / norm)))) if norm else 180.0


def decide(f: Features, s: Settings) -> Suggestion:
    """The proposal for one cut from its features, by the decision table."""
    out = Suggestion(0, "", "", 0, "hard cut", None, 0.0, ["no strong difference across the cut"])
    mag_out, mag_in = math.hypot(*f.flow_out), math.hypot(*f.flow_in)
    sub_out, sub_in = math.hypot(*f.subject_out), math.hypot(*f.subject_in)
    delta = f.lightness_in - f.lightness_out
    fast = mag_out >= s.whip_flow and mag_in >= s.whip_flow
    coherent = _angle_between(f.flow_out, f.flow_in) <= s.match_angle_deg
    blurred = f.sharp_out <= s.whip_sharpness and f.sharp_in <= s.whip_sharpness
    similar_speed = fast and 0.5 <= mag_in / mag_out <= 2.0
    if fast and coherent and blurred and similar_speed:
        effect = "whip-left" if f.flow_out[0] < 0 else "whip-right"
        out.proposal, out.effect, out.score = effect, effect, min(mag_out, mag_in) / s.whip_flow
        out.reasons = [
            f"both sides pan fast and coherently ({mag_out:.3f} and {mag_in:.3f} widths per frame)",
            "the frames at the cut are blurred against the far ones",
        ]
    elif abs(delta) >= s.lightness_jump:
        effect = "flash" if delta > 0 else "dip-black"
        out.proposal, out.effect, out.score = effect, effect, abs(delta) / s.lightness_jump
        out.reasons = [f"mean lightness changes by {delta:+.0f} across the cut"]
        out.alternatives = ["dip-white" if delta > 0 else "flash"]
    elif f.colour_delta >= s.colour_jump:
        effect = "flash" if delta > 0 else "dip-black"
        out.proposal, out.effect, out.score = effect, effect, f.colour_delta / s.colour_jump
        out.reasons = [
            f"mean colour changes by dE {f.colour_delta:.1f} across the cut "
            f"(heuristic limit {s.colour_jump:g})"
        ]
        out.alternatives = ["dip-white" if delta > 0 else "flash"]
    elif f.scale_ratio >= s.zoom_ratio:
        out.proposal, out.effect = "zoom-punch", "zoom-punch"
        out.score = f.scale_ratio / s.zoom_ratio
        out.reasons = [f"the incoming subject is {f.scale_ratio:.2f} times larger (pull in)"]
    elif (
        min(sub_out, sub_in) > s.still_flow
        and _angle_between(f.subject_out, f.subject_in) <= s.match_angle_deg
        and 0.5 <= sub_in / sub_out <= 2.0
        and f.centre_distance <= s.match_distance
    ):
        out.proposal, out.score = "match-cut candidate", 0.5
        out.reasons = [
            f"subject centres are {f.centre_distance:.2f} of the diagonal apart and the "
            "motion direction agrees: a hard cut on the action, to be judged by eye"
        ]
    return out


def apply_caps(found: list[Suggestion], seconds: float, s: Settings) -> list[Suggestion]:
    """Demotes the weakest designed transitions to hard cuts beyond the frequency caps."""
    room = max(1, math.ceil(seconds / s.seconds_per_transition))
    uses: Counter[str] = Counter()
    kept = 0
    for each in sorted(found, key=lambda item: -item.score):
        if each.effect is None:
            continue
        loud = each.effect in LOUD
        why = None
        if kept >= room:
            why = f"frequency cap: {room} designed transition(s) for {seconds:.0f} s"
        elif loud and uses[each.effect] >= s.loud_uses:
            why = f"frequency cap: {each.effect} already used {s.loud_uses} times"
        if why:
            each.reasons.append(f"{each.proposal} demoted to a hard cut; {why}")
            each.proposal, each.effect = "hard cut", None
            continue
        kept += 1
        uses[each.effect] += 1
    return found


class CutReader:
    """Measures the frames either side of a cut; needs numpy and OpenCV."""

    def __init__(self, settings: Settings, sampler: FrameSampler | None = None) -> None:
        self._np, self._cv2 = need("numpy", "transitions"), need("cv2", "transitions")
        self._settings = settings
        self._sampler = sampler or FrameSampler()

    def _frames(self, piece: Piece, fps: float, last: bool) -> Frames:
        count = min(self._settings.window_frames, piece.frames)
        assert piece.source is not None
        offset = piece.seek_s + (piece.frames - count) / fps if last else piece.seek_s
        raw = self._sampler.take_run(piece.source.path, offset, count, fps, SIDE)
        np = self._np
        frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, SIDE, SIDE, 3)
        if len(frames) < 2:
            raise FfkitError(f"{piece.source.path.name}: too few frames around the cut")
        return cast("Frames", frames)

    def _saliency(self, frame: Frames) -> Mask:
        """A subject mask: the spectral-residual saliency map above its mean plus one deviation."""
        cv2, np = self._cv2, self._np
        ok, found = cv2.saliency.StaticSaliencySpectralResidual_create().computeSaliency(frame)
        if not ok:
            return cast("Mask", np.ones(frame.shape[:2], dtype=bool))
        mask = found > found.mean() + found.std()
        return cast("Mask", mask if mask.any() else np.ones(frame.shape[:2], dtype=bool))

    def _flow(self, frames: Frames, mask: Mask | None) -> tuple[float, float]:
        """Mean motion in frame widths per frame: the global shift by phase correlation, or
        optical flow over the subject mask."""
        cv2, np = self._cv2, self._np
        gray = [cv2.cvtColor(each, cv2.COLOR_BGR2GRAY).astype(np.float32) for each in frames]
        window = cv2.createHanningWindow((SIDE, SIDE), cv2.CV_32F)
        total = np.zeros(2)
        for before, after in pairwise(gray):
            if mask is None:
                (dx, dy), response = cv2.phaseCorrelate(before, after, window)
                # A flat or unrelated pair has no peak to trust, so it counts as still.
                total += (dx, dy) if response >= MIN_RESPONSE else (0.0, 0.0)
            else:
                flow = cv2.calcOpticalFlowFarneback(
                    before.astype(np.uint8), after.astype(np.uint8), None, 0.5, 3, 15, 3, 5, 1.2, 0
                )
                total += flow[mask].mean(axis=0)
        mean = total / (len(gray) - 1) / SIDE
        return float(mean[0]), float(mean[1])

    def _sharpness(self, frames: Frames, at_cut_first: bool) -> float:
        """Laplacian variance of the three frames nearest the cut over the three farthest."""
        cv2 = self._cv2
        var = [
            cv2.Laplacian(cv2.cvtColor(each, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
            for each in frames
        ]
        near, far = (var[:3], var[-3:]) if at_cut_first else (var[-3:], var[:3])
        # A frame with no detail at all has nothing to lose to blur.
        return float(sum(near) / sum(far)) if sum(far) > 1e-6 else 1.0

    def _centre_scale(
        self, frames: Frames, at_cut_first: bool
    ) -> tuple[NDArray[np.float64], float]:
        """Centre and size (square root of the area share) of the subject mask, averaged over
        the three frames nearest the cut."""
        np = self._np
        near = frames[:3] if at_cut_first else frames[-3:]
        masks = [self._saliency(each) for each in near]
        centres = [np.array(np.nonzero(mask)[::-1]).mean(axis=1) / SIDE for mask in masks]
        return np.mean(centres, axis=0), float(np.mean([math.sqrt(m.mean()) for m in masks]))

    def read(self, before: Piece, after: Piece, fps: float, zooms: tuple[float, float]) -> Features:
        cv2, np = self._cv2, self._np
        out, into = self._frames(before, fps, True), self._frames(after, fps, False)
        centre_out, size_out = self._centre_scale(out, False)
        centre_in, size_in = self._centre_scale(into, True)
        lab = []
        for each in (out[-1], into[0]):
            mean = cv2.cvtColor(each.astype(np.float32) / 255, cv2.COLOR_BGR2Lab).reshape(-1, 3)
            light, green, blue = mean.mean(axis=0)
            lab.append((float(light), float(green), float(blue)))
        return Features(
            lightness_out=lab[0][0],
            lightness_in=lab[1][0],
            colour_delta=delta_e(lab[0], lab[1]),
            scale_ratio=size_in / size_out * zooms[1] / zooms[0],
            centre_distance=float(np.hypot(*(centre_out - centre_in)) / math.sqrt(2)),
            flow_out=self._flow(out, None),
            flow_in=self._flow(into, None),
            subject_out=self._flow(out, self._saliency(out[-1])),
            subject_in=self._flow(into, self._saliency(into[0])),
            sharp_out=self._sharpness(out, False),
            sharp_in=self._sharpness(into, True),
        )


def _song_parts(plan: RenderPlan, grid: SongGrid | None) -> tuple[AudioPart, ...]:
    """The runs of the song on the timeline: those of the file the analysis names, else the beds
    of a reel edit. A plan with neither has no song to place."""
    if grid is not None and grid.song_file is not None:
        named = grid.song_file.resolve()
        found = tuple(part for part in plan.parts if part.source.path.resolve() == named)
        if found:
            return found
    return tuple(part for part in plan.parts if part.part_id.startswith("bed"))


def beat_offset(
    at_s: float, parts: tuple[AudioPart, ...], beats_s: tuple[float, ...], grid: int, fps: float
) -> float | None:
    """Frames from the cut at `at_s` to the nearest beat of the song run under it, or None when
    no run of the song plays there. A plan without any run reads the beats as reel time."""
    if not parts:
        shift = 0.0
    else:
        under = [p for p in parts if p.start / grid <= at_s < (p.start + p.frames) / grid]
        if not under:
            return None
        shift = under[-1].start / grid - under[-1].seek_s
    nearest = min(beats_s, key=lambda beat: abs(beat + shift - at_s))
    return round((at_s - nearest - shift) * fps, 1)


def suggest(
    plan: RenderPlan,
    source: Path,
    settings: Settings,
    *,
    song: SongGrid | None = None,
    stated: Mapping[str, str] | None = None,
    reader: CutReader | None = None,
) -> dict[str, object]:
    """The proposals for every cut of the planned film, as the JSON document; `source` is the
    reel edit or manifest the plan came from. `stated` maps a shot to the transition the source
    asks for into it, which a plan drops when the clip has no handle to play it."""
    reader = reader or CutReader(settings)
    fps = float(plan.rate)
    parts = _song_parts(plan, song)
    found: list[Suggestion] = []
    for number, (before, after) in enumerate(zip(plan.pieces, plan.pieces[1:], strict=False), 1):
        one = Suggestion(
            number, before.shot_id, after.shot_id, after.start, "hard cut", None, 0.0, []
        )
        if before.source is None or after.source is None:
            one.reasons.append("a side has no picture file, so nothing was measured")
        else:
            zooms = (
                before.punch.zoom if before.punch else 1.0,
                after.punch.zoom if after.punch else 1.0,
            )
            features = reader.read(before, after, fps, zooms)
            one = replace(decide(features, settings), cut=number, before=before.shot_id)
            one.after, one.frame, one.features = after.shot_id, after.start, features
        if song is not None and song.beats_s:
            one.beat_offset_frames = beat_offset(
                after.start / fps, parts, song.beats_s, plan.grid, fps
            )
        chosen = (stated or {}).get(after.shot_id)
        if chosen is None and after.joint is not None:
            chosen = after.joint.applied.effect.effect_id
        if chosen is not None:
            one.reasons.append(f"the edit already states {chosen}")
            one.proposal, one.effect, one.score = f"keep {chosen}", None, 0.0
        found.append(one)
    apply_caps(found, plan.seconds, settings)
    return {
        "schema": SCHEMA,
        "edit": str(source),
        "settings": {
            **asdict(settings),
            "note": "heuristic thresholds, UNTESTED on real footage; proposals are for review",
        },
        "cuts": [asdict(each) for each in found],
    }


def describe(document: dict[str, Any]) -> str:
    lines = []
    for cut in document["cuts"]:
        beat = cut["beat_offset_frames"]
        tail = "" if beat is None else f" (cut {beat:+g} frames from a beat)"
        lines.append(
            f"cut {cut['cut']} {cut['before']} > {cut['after']} at frame {cut['frame']}: "
            f"{cut['proposal']}{tail}"
        )
        lines += [f"    {reason}" for reason in cut["reasons"]]
    lines.append(str(document["settings"]["note"]))
    return "\n".join(lines)


def check_new(path: Path) -> None:
    if path.exists():
        raise FfkitError(f"{path} exists; ffkit never overwrites a file")
