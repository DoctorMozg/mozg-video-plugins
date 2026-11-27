"""The arithmetic of subject tracking: detections to tracks, the subject to choose, and a smooth
crop path that keeps it framed. Pure Python, so it runs and tests without OpenCV."""

from __future__ import annotations

import itertools
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from ffkit.errors import FfkitError
from ffkit.reframe_path import CropShot, Key

LOG = logging.getLogger(__name__)

SUBJECTS = ("auto", "left", "right", "largest", "action")
# A track older than this without a detection is closed.
MAX_GAP_S = 1.0
# A track must hold this share of the best track's detections to be a candidate for left/right.
MIN_SHARE = 0.25
# The subject track must cover this share of a shot's samples, or the motion centre is used.
MIN_COVERAGE = 0.3


@dataclass(frozen=True)
class Detection:
    """The head of the subject at `t`: its centre in source pixels, its height, and what saw it."""

    t: float
    x: float
    y: float
    head_h: float
    kind: str
    # How much of the picture moved around it, in small-picture pixels; read only by `action`.
    energy: float = 0.0


@dataclass(frozen=True)
class FitSettings:
    """How the window follows. Starting values, measured on synthetic clips and one phone clip."""

    aspect: tuple[int, int]
    max_zoom: float = 1.0
    # Time constant of each pass, forward and backward, of the critically damped filter.
    smooth_s: float = 0.12
    # The window stays still while the subject is within this share of its size of the centre.
    dead_zone: float = 0.05
    # Room left in front of a moving subject, at most this share of the window, from the speed.
    lead_room: float = 0.06
    lead_s: float = 0.5
    speed_window_s: float = 0.5
    # The head fills this share of the window's height when zoomed.
    head_share: float = 0.2
    step_s: float = 1 / 30
    tolerance_px: float = 0.75

    def __post_init__(self) -> None:
        if self.max_zoom < 1 or self.smooth_s <= 0 or min(self.aspect) <= 0:
            raise ValueError(f"unusable reframe settings: {self}")


@dataclass(frozen=True)
class Box:
    """A box the user drew round the subject: `t` seconds of the source, pixels of the picture."""

    t: float
    x: float
    y: float
    w: float
    h: float

    @property
    def centre(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


def parse_box(text: str) -> Box:
    """'T:X,Y,W,H' as a Box."""
    when, _, rest = text.partition(":")
    try:
        t = float(when)
        x, y, w, h = (float(part) for part in rest.split(","))
    except ValueError:
        raise FfkitError(f"a box is written T:X,Y,W,H in numbers, got {text!r}") from None
    if t < 0 or w <= 0 or h <= 0:
        raise FfkitError(f"a box needs a time of 0 or more and a positive size, got {text!r}")
    return Box(t, x, y, w, h)


def seed_plan(times: Sequence[float], seeds: Sequence[float]) -> list[tuple[int, int]]:
    """For each sample time, the seed it is tracked from and the sample that seed sits on, as
    (seed number, sample number). A seed sits on the sample nearest its time; samples before the
    first seed follow it backward, and each later one follows the last seed at or before it."""
    if not times or not seeds:
        raise ValueError("a seed plan needs samples and seeds")
    order = sorted(range(len(seeds)), key=lambda n: seeds[n])
    sits = [min(range(len(times)), key=lambda i: abs(times[i] - seeds[n])) for n in order]
    plan = []
    for index in range(len(times)):
        chosen = 0
        for rank, sample in enumerate(sits):
            if sample <= index:
                chosen = rank
        plan.append((order[chosen], sits[chosen]))
    return plan


def parse_aspect(text: str) -> tuple[int, int]:
    """'9:16' as (9, 16)."""
    width, _, height = text.partition(":")
    try:
        found = (int(width), int(height))
    except ValueError:
        raise FfkitError(f"an aspect is written W:H, such as 9:16, got {text!r}") from None
    if min(found) <= 0:
        raise FfkitError(f"an aspect is written W:H with positive numbers, got {text!r}")
    return found


def window_size(source: tuple[int, int], aspect: tuple[int, int], zoom: float) -> tuple[int, int]:
    """The largest window of `aspect` inside the source, made `zoom` times smaller."""
    src_w, src_h = source
    width = min(src_w, src_h * aspect[0] / aspect[1])
    height = width * aspect[1] / aspect[0]
    return max(2, round(width / zoom)), max(2, round(height / zoom))


def link_tracks(frames: Sequence[Sequence[Detection]], gate_px: float) -> list[list[Detection]]:
    """Joins the detections of successive samples into tracks by the nearest head within the gate
    (grown with the head's size); each detection joins at most one track per sample."""
    tracks: list[list[Detection]] = []
    for found in frames:
        taken: set[int] = set()
        for each in sorted(found, key=lambda d: -d.head_h):
            best, best_distance = None, math.inf
            for number, track in enumerate(tracks):
                last = track[-1]
                gap = each.t - last.t
                if number in taken or gap > MAX_GAP_S or gap < 0:
                    continue
                reach = max(gate_px, 3 * last.head_h)
                distance = math.hypot(each.x - last.x, each.y - last.y)
                if distance <= reach and distance < best_distance:
                    best, best_distance = number, distance
            if best is None:
                tracks.append([each])
            else:
                tracks[best].append(each)
                taken.add(best)
    return tracks


def _weight(track: Sequence[Detection]) -> float:
    return len(track) * median(each.head_h for each in track)


def pick_track(tracks: Sequence[Sequence[Detection]], subject: str) -> Sequence[Detection] | None:
    """The track to follow: the most persistent and largest one (auto), the biggest heads
    (largest), or the leftmost or rightmost among the tracks that last."""
    if subject not in SUBJECTS:
        raise ValueError(f"subject is one of {', '.join(SUBJECTS)}, got {subject!r}")
    if not tracks:
        return None
    most = max(len(track) for track in tracks)
    lasting = [track for track in tracks if len(track) >= MIN_SHARE * most]
    if subject == "auto":
        return max(tracks, key=_weight)
    if subject == "largest":
        return max(lasting, key=lambda track: median(each.head_h for each in track))
    if subject == "action":
        busiest = max(tracks, key=lambda track: sum(each.energy for each in track))
        return busiest if sum(each.energy for each in busiest) > 0 else max(tracks, key=_weight)
    side = min if subject == "left" else max
    return side(lasting, key=lambda track: sum(each.x for each in track) / len(track))


def series_of(track: Sequence[Detection]) -> list[tuple[float, float, float]]:
    """(t, x, y) of the track, one point per detection."""
    return [(each.t, each.x, each.y) for each in track]


def _interp(points: Sequence[tuple[float, float]], t: float) -> float:
    if t <= points[0][0]:
        return points[0][1]
    for (t0, a), (t1, b) in itertools.pairwise(points):
        if t <= t1:
            return a + (b - a) * (t - t0) / (t1 - t0)
    return points[-1][1]


def _smooth_damp(
    now: float, target: float, speed: float, smooth_s: float, dt: float
) -> tuple[float, float]:
    """One step of a critically damped spring to `target`: it never overshoots on a held target."""
    omega = 2.0 / smooth_s
    x = omega * dt
    decay = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
    change = now - target
    temp = (speed + omega * change) * dt
    speed = (speed - omega * temp) * decay
    return target + (change + temp) * decay, speed


def _damped(values: Sequence[float], steps: Sequence[float], smooth_s: float) -> list[float]:
    """The values through a critically damped spring, started on the first one."""
    out = [values[0]]
    speed = 0.0
    for value, dt in zip(values[1:], steps, strict=True):
        now, speed = _smooth_damp(out[-1], value, speed, smooth_s, dt)
        out.append(now)
    return out


def _zero_lag(values: Sequence[float], steps: Sequence[float], smooth_s: float) -> list[float]:
    """The values through the spring forward and then backward in time: the lag of the two passes
    cancels, so a steady move is followed without delay. The path is made offline, so it may."""
    forward = _damped(values, steps, smooth_s)
    return _damped(forward[::-1], steps[::-1], smooth_s)[::-1]


def _hold(values: Sequence[float], half: float) -> list[float]:
    """The values with a dead zone: the output stays put while the input is within `half` of it,
    and otherwise follows the input at that distance."""
    out = [values[0]]
    for value in values[1:]:
        gap = value - out[-1]
        out.append(out[-1] if abs(gap) <= half else value - math.copysign(half, gap))
    return out


def _simplify(keys: list[Key], tolerance: float) -> list[Key]:
    """Douglas-Peucker on time against both coordinates: keys the straight line between their
    neighbours would put within `tolerance` pixels are dropped."""
    if len(keys) < 3:
        return keys
    first, last = keys[0], keys[-1]
    worst, where = 0.0, 0
    for index, key in enumerate(keys[1:-1], start=1):
        part = (key.t - first.t) / (last.t - first.t)
        error = max(
            abs(key.x - (first.x + (last.x - first.x) * part)),
            abs(key.y - (first.y + (last.y - first.y) * part)),
        )
        if error > worst:
            worst, where = error, index
    if worst <= tolerance:
        return [first, last]
    return _simplify(keys[: where + 1], tolerance)[:-1] + _simplify(keys[where:], tolerance)


def fit_shot(
    source: tuple[int, int],
    subject: Sequence[tuple[float, float, float]],
    head_h: float | None,
    span: tuple[float, float],
    settings: FitSettings,
    anchor_y: float = 1 / 3,
) -> CropShot:
    """The window path of one shot over `span` seconds. `subject` is (t, x, y) of the head in
    source pixels, in time order; nothing in it means the picture's centre is held. The path
    starts on the subject: a shot never glides in from the one before. `anchor_y` is how far down
    the window the subject sits: a third for a head, a half for the centre of a moving thing."""
    zoom = 1.0
    if head_h and settings.max_zoom > 1:
        _, height0 = window_size(source, settings.aspect, 1.0)
        zoom = min(settings.max_zoom, max(1.0, settings.head_share * height0 / head_h))
    width, height = window_size(source, settings.aspect, zoom)
    room_x, room_y = source[0] - width, source[1] - height
    start, end = span
    count = max(1, math.ceil((end - start) / settings.step_s))
    times = sorted({start + min(end - start, i * settings.step_s) for i in range(count + 1)})
    steps = [b - a for a, b in itertools.pairwise(times)]
    if not subject:
        subject = [(start, source[0] / 2, source[1] / 2)]
    xs = [(t, x) for t, x, _ in subject]
    ys = [(t, y) for t, _, y in subject]
    reach = settings.speed_window_s
    goal_x, goal_y = [], []
    for t in times:
        slope = (_interp(xs, t + reach) - _interp(xs, t - reach)) / (2 * reach)
        cap = settings.lead_room * width
        lead = max(-cap, min(cap, slope * settings.lead_s))
        # The window's top-left that centres the subject horizontally with room in front of its
        # motion, and puts the head on the upper third vertically.
        goal_x.append(max(0.0, min(float(room_x), _interp(xs, t) + lead - width / 2)))
        goal_y.append(max(0.0, min(float(room_y), _interp(ys, t) - height * anchor_y)))
    paths = [
        _zero_lag(_hold(goals, settings.dead_zone * size), steps, settings.smooth_s)
        for goals, size in ((goal_x, width), (goal_y, height))
    ]
    keys = [
        Key(t, max(0.0, min(float(room_x), x)), max(0.0, min(float(room_y), y)))
        for t, x, y in zip(times, paths[0], paths[1], strict=True)
    ]
    kept = _simplify(keys, settings.tolerance_px)
    LOG.debug("path of %.2f-%.2f s: %d fine keys kept as %d", start, end, len(keys), len(kept))
    return CropShot(start, end, width, height, tuple(kept))
