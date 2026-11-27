"""Animation principles as actions that compile to plain keyed tracks: moves with anticipation and
settle, squash and stretch, blinks, walk cycles and idle breathing. The stage never sees an action.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from animkit.lipsync import BASIC_MOUTHS, MouthTiming, read_cues
from animkit.scene_model import (
    CAMERA,
    CAMERA_PROPERTIES,
    EASINGS,
    NUMBER_PROPERTIES,
    STEPPINGS,
    Key,
    Part,
    SceneError,
    Track,
    mapping,
    number,
    only,
)

ACTIONS = ("move", "squash", "blink", "walk", "idle", "lipsync", "exposure", "show", "hide")
# Two times this close are one instant: 0.1 + 1.0 and 1.1 differ by an ulp.
TOUCH_TOLERANCE_S = 1e-9
# Blink timing: mean gap 2.5 s, spread 2.0 s (Live2D Cubism SDK EyeBlink defaults,
# docs.live2d.com, read 2026-11-18); the frames of one blink, 2 closing, 1 held, 3 opening
# (Bloop Animation "blinking animation" tutorial, read 2026-11-18).
BLINK_MEAN_S = 2.5
BLINK_SPREAD_S = 2.0
BLINK_SHORTEST_GAP_S = 0.5
BLINK_FRAMES = ("half", "closed", "closed", "half", "half", "open")

# One stride of a walk in eight poses (contact, down, passing, up, for each leg), in degrees of
# forward swing for the thigh and of knee bend for the shin. Design values, UNTESTED against a
# reference walk; arms swing against the legs at ARM_SWING of the thigh.
WALK_PHASES = (0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1.0)
WALK_THIGH = (25.0, 15.0, 0.0, -15.0, -25.0, -15.0, 5.0, 22.0)
WALK_SHIN = (0.0, 15.0, 5.0, 5.0, 15.0, 45.0, 60.0, 20.0)
# The hip is lowest on the down poses and highest on the up poses, in units of `bob`.
WALK_HIP = (0.0, 1.0, 0.0, -1.0, 0.0, 1.0, 0.0, -1.0)
ARM_SWING = 0.7
# A one-piece leg (a front-view rig from a part sheet) swings on the thigh's curve with no knee,
# to 13 degrees at most: the hand-keyed shuffle of one 60 s cutout film, 2026-11-18; UNTESTED.
LEG_SWING = 13 / max(WALK_THIGH)
KNEE_ROLES = ("thigh_l", "shin_l", "thigh_r", "shin_r")
LEG_ROLES = ("leg_l", "leg_r")
WALK_ROLES = ("hip", *KNEE_ROLES, *LEG_ROLES, "arm_l", "arm_r")


@dataclass(frozen=True)
class _MoveSpec:
    where: str
    start: float
    end: float
    origin: float | None
    to: float
    anticipation: float
    lead_s: float
    settle: str
    drift: float
    hold_s: float

    @property
    def first(self) -> float:
        return self.start - self.lead_s

    @property
    def last(self) -> float:
        return self.end + self.hold_s if self.drift else self.end

    @property
    def rests_at(self) -> float:
        return self.to + self.drift

    def keys(self, origin: float) -> list[Key]:
        """The wind-up goes the other way by `anticipation` of the move, then the move settles."""
        keys = [Key(self.first, origin)]
        if self.anticipation:
            keys.append(
                Key(self.start, origin - self.anticipation * (self.to - origin), "cubic-out")
            )
        keys.append(Key(self.end, self.to, self.settle))
        if self.drift:
            keys.append(Key(self.last, self.rests_at))
        return keys


@dataclass(frozen=True)
class _SquashSpec:
    where: str
    t: float
    amount: float
    stretch: float
    frames: float


class ActionCompiler:
    """Turns each action into keyed tracks; two actions may not key the same property of a part."""

    def __init__(self, parts: Mapping[str, Part], duration_s: float, fps: Fraction) -> None:
        self._parts = parts
        self._duration = duration_s
        self._fps = fps

    def compile(self, value: object) -> tuple[Track, ...]:
        if not isinstance(value, list):
            raise SceneError(f"actions must be a list, got {value!r}")
        moves: dict[tuple[str, str], list[_MoveSpec]] = {}
        squashes: dict[str, list[_SquashSpec]] = {}
        shows: dict[str, list[tuple[float, bool, str]]] = {}
        tracks: list[Track] = []
        for index, raw in enumerate(value):
            item = mapping(raw, f"actions[{index}]")
            kind = item.get("do")
            if kind not in ACTIONS:
                raise SceneError(
                    f"actions[{index}].do must be one of {', '.join(ACTIONS)}, got {kind!r}"
                )
            where = f"actions[{index}] ({kind})"
            if kind == "move":
                part, prop, move = self._move(item, where)
                moves.setdefault((part, prop), []).append(move)
            elif kind == "squash":
                part, squash = self._squash(item, where)
                squashes.setdefault(part, []).append(squash)
            elif kind in ("show", "hide"):
                part, when = self._visibility(item, where)
                shows.setdefault(part, []).append((when, kind == "show", where))
            elif kind == "blink":
                tracks.append(self._blink(item, where))
            elif kind == "walk":
                tracks += self._walk(item, where)
            elif kind == "idle":
                tracks.append(self._idle(item, where))
            elif kind == "exposure":
                tracks.append(self._exposure(item, where))
            else:
                tracks.append(self._lipsync(item, where))
        tracks += [self._chain(part, prop, specs) for (part, prop), specs in moves.items()]
        tracks += [self._squash_track(part, specs) for part, specs in squashes.items()]
        tracks += [self._visibility_track(part, events) for part, events in shows.items()]
        return tuple(tracks)

    def _part(self, item: Mapping[str, object], where: str, field: str = "part") -> Part:
        part = self._parts.get(str(item.get(field)))
        if part is None:
            raise SceneError(f"{where}: {field} {item.get(field)!r} is not a part")
        return part

    def _inside(self, value: float, what: str) -> float:
        if not 0 <= value <= self._duration:
            raise SceneError(
                f"{what} falls at {value:g} s, outside the scene's 0 to {self._duration:g} s"
            )
        return value

    def _seconds(self, frames: float) -> float:
        return float(Fraction(frames) / self._fps)

    def _move(self, item: dict[str, object], where: str) -> tuple[str, str, _MoveSpec]:
        only(item, where, {"do", "part", "prop", "from", "to", "start", "end", "anticipation",
                           "lead_s", "settle", "hold_drift", "hold_s"})  # fmt: skip
        # The camera is no part, yet its pan, dolly and lens move like one.
        on_camera = item.get("part") == CAMERA
        target = CAMERA if on_camera else self._part(item, where).id
        props = CAMERA_PROPERTIES if on_camera else NUMBER_PROPERTIES
        prop = item.get("prop")
        if prop not in props:
            raise SceneError(f"{where}: prop must be one of {', '.join(props)}, got {prop!r}")
        anticipation = number(item.get("anticipation", 0), f"{where}.anticipation")
        if not 0 <= anticipation <= 1:
            raise SceneError(f"{where}: anticipation is a share of the move, 0 to 1")
        settle = item.get("settle", "cubic-in-out")
        if settle not in EASINGS:
            raise SceneError(f"{where}: settle must be one of {', '.join(EASINGS)}, got {settle!r}")
        spec = _MoveSpec(
            where=where,
            start=number(item.get("start"), f"{where}.start"),
            end=number(item.get("end"), f"{where}.end"),
            origin=number(item["from"], f"{where}.from") if "from" in item else None,
            to=number(item.get("to"), f"{where}.to"),
            anticipation=anticipation,
            lead_s=number(item.get("lead_s", 0.15 if anticipation else 0), f"{where}.lead_s"),
            settle=str(settle),
            drift=number(item.get("hold_drift", 0), f"{where}.hold_drift"),
            hold_s=number(item.get("hold_s", 0.5), f"{where}.hold_s"),
        )
        if spec.end <= spec.start:
            raise SceneError(f"{where}: end {spec.end:g} must come after start {spec.start:g}")
        self._inside(spec.first, f"{where}: the wind-up")
        self._inside(spec.last, f"{where}: the end")
        return target, str(prop), spec

    @staticmethod
    def _chain(part: str, prop: str, specs: list[_MoveSpec]) -> Track:
        """Moves of one property play one after another; each starts where the one before rests."""
        specs.sort(key=lambda spec: spec.first)
        keys: list[Key] = []
        before: _MoveSpec | None = None
        for spec in specs:
            if before is None:
                if spec.origin is None:
                    raise SceneError(f"{spec.where}: the first move of {part}.{prop} needs from")
                origin = spec.origin
            else:
                if spec.first < before.last - TOUCH_TOLERANCE_S:
                    raise SceneError(
                        f"{spec.where} starts at {spec.first:g} s, before the move before it "
                        f"ends at {before.last:g} s"
                    )
                if spec.origin is not None and spec.origin != before.rests_at:
                    raise SceneError(
                        f"{spec.where}: from {spec.origin:g} is not where the move before it "
                        f"rests, {before.rests_at:g}"
                    )
                origin = before.rests_at
            added = spec.keys(origin)
            # A move starting as the one before ends finds its first key already there.
            if before is not None and spec.first <= before.last + TOUCH_TOLERANCE_S:
                added = added[1:]
            keys += added
            before = spec
        return Track(part, prop, tuple(keys))

    def _squash(self, item: dict[str, object], where: str) -> tuple[str, _SquashSpec]:
        only(item, where, {"do", "part", "t", "amount", "stretch", "frames"})
        part = self._part(item, where)
        amount = number(item.get("amount", 0.3), f"{where}.amount")
        if not 0 < amount < 1:
            raise SceneError(f"{where}: amount must be above 0 and below 1, got {amount}")
        stretch = number(item.get("stretch", amount / 2), f"{where}.stretch")
        if not 0 <= stretch < 1:
            raise SceneError(f"{where}: stretch must be 0 to below 1, got {stretch}")
        frames = number(item.get("frames", 2), f"{where}.frames")
        if not 1 <= frames <= 12:
            raise SceneError(f"{where}: frames must be 1 to 12, got {frames}")
        # The squash peaks on a frame, so that the impact frame itself shows it.
        t = float(round(number(item.get("t"), f"{where}.t") * self._fps) / self._fps)
        return part.id, _SquashSpec(where, t, amount, stretch, frames)

    def _squash_track(self, part: str, specs: list[_SquashSpec]) -> Track:
        """Stretched as it falls, squashed on the impact frame, a small rebound, then at rest."""
        keys: list[Key] = []
        specs.sort(key=lambda spec: spec.t)
        for spec in specs:
            f = self._seconds(spec.frames)
            times = (spec.t - 3 * f, spec.t - f, spec.t, spec.t + 2 * f, spec.t + 4 * f)
            self._inside(times[0], f"{spec.where}: the fall before the impact")
            self._inside(times[-1], f"{spec.where}: the settle after the impact")
            if keys and times[0] <= keys[-1].t:
                raise SceneError(f"{spec.where} overlaps the squash before it on {part}")
            keys += [
                Key(times[0], 1.0),
                Key(times[1], 1 + spec.stretch, "cubic-in"),
                Key(times[2], 1 - spec.amount, "linear"),
                Key(times[3], 1 + spec.amount / 4, "cubic-out"),
                Key(times[4], 1.0),
            ]
        return Track(part, "squash", tuple(keys), stepping=STEPPINGS["ones"])

    def _visibility(self, item: dict[str, object], where: str) -> tuple[str, float]:
        only(item, where, {"do", "part", "at"})
        part = self._part(item, where)
        # The change lands on a frame, so that the frame itself is the first one that shows it.
        at = self._inside(number(item.get("at"), f"{where}.at"), f"{where}.at")
        return part.id, float(round(at * self._fps) / self._fps)

    @staticmethod
    def _visibility_track(part: str, events: list[tuple[float, bool, str]]) -> Track:
        """Opacity held at 1 or 0 between the changes; before the first one the part shows the
        opposite of what it changes to."""
        events.sort(key=lambda event: event[0])
        for (before, _, _), (after, _, where) in itertools.pairwise(events):
            if after == before:
                raise SceneError(f"{where}: {part} changes twice at {after:g} s")
        first_at, first_shows, _ = events[0]
        keys = [] if first_at == 0 else [Key(0.0, 0.0 if first_shows else 1.0, hold=True)]
        keys += [Key(at, 1.0 if shows else 0.0, hold=True) for at, shows, _ in events]
        return Track(part, "opacity", tuple(keys), stepping=STEPPINGS["ones"])

    def _blink(self, item: dict[str, object], where: str) -> Track:
        only(item, where, {"do", "part", "from", "to", "seed", "mean_s", "spread_s", "drawings"})
        part = self._part(item, where)
        named = {str(k): str(v) for k, v in mapping(item.get("drawings", {}), where).items()}
        drawings = {"open": "open", "closed": "closed", **named}
        # Without a half-shut drawing the eye goes straight from open to shut.
        drawings.setdefault("half", "half" if "half" in part.swaps else drawings["closed"])
        missing = sorted({name for name in drawings.values() if name not in part.swaps})
        if missing:
            raise SceneError(f"{where}: part {part.id} has no drawing {', '.join(missing)}")
        begin = self._inside(number(item.get("from", 0), f"{where}.from"), f"{where}.from")
        finish = self._inside(number(item.get("to", self._duration), f"{where}.to"), f"{where}.to")
        mean = number(item.get("mean_s", BLINK_MEAN_S), f"{where}.mean_s")
        spread = number(item.get("spread_s", BLINK_SPREAD_S), f"{where}.spread_s")
        seed = item.get("seed", 0)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise SceneError(f"{where}.seed must be a whole number, got {seed!r}")
        draw = random.Random(seed)

        def gap() -> float:
            return max(BLINK_SHORTEST_GAP_S, draw.uniform(mean - spread, mean + spread))

        frame = self._seconds(1)
        length = len(BLINK_FRAMES) * frame
        keys = [Key(0.0, drawings["open"])]
        t = begin + gap()
        while t + length <= finish:
            start = round(t * self._fps) / self._fps
            keys += [
                Key(float(start) + i * frame, drawings[name]) for i, name in enumerate(BLINK_FRAMES)
            ]
            t = float(start) + length + gap()
        return Track(part.id, "swap", _without_repeats(keys), stepping=STEPPINGS["ones"])

    def _walk(self, item: dict[str, object], where: str) -> list[Track]:
        only(item, where, {"do", "parts", "period_s", "facing", "swing", "bob", "stepping"})
        roles = mapping(item.get("parts"), f"{where}.parts")
        unknown = sorted(set(roles) - set(WALK_ROLES))
        if unknown:
            raise SceneError(
                f"{where}.parts has no role {', '.join(unknown)}; "
                f"the roles are {', '.join(WALK_ROLES)}"
            )
        jointed = any(role in roles for role in KNEE_ROLES)
        if jointed and any(role in roles for role in LEG_ROLES):
            raise SceneError(f"{where}.parts takes thighs and shins or one-piece legs, not both")
        for needed in KNEE_ROLES if jointed else LEG_ROLES:
            if needed not in roles:
                raise SceneError(
                    f"{where}.parts needs {needed}: thigh_l, shin_l, thigh_r and shin_r, or "
                    "leg_l and leg_r for one-piece legs"
                )
        period = number(item.get("period_s", 1.0), f"{where}.period_s")
        if not 0.2 <= period <= 10:
            raise SceneError(f"{where}: period_s must be 0.2 to 10, got {period}")
        facing = item.get("facing", "right")
        if facing not in ("right", "left"):
            raise SceneError(f"{where}: facing must be right or left, got {facing!r}")
        stepping = item.get("stepping", "twos")
        if stepping not in STEPPINGS:
            raise SceneError(f"{where}: stepping must be one of {', '.join(STEPPINGS)}")
        # A positive SVG angle turns clockwise, which swings a hanging leg back on a figure facing
        # right; a knee bends the other way from a forward swing.
        forward = -1.0 if facing == "right" else 1.0
        swing = number(item.get("swing", 1.0), f"{where}.swing")
        bob = number(item.get("bob", 4.0), f"{where}.bob")
        part_of = {role: self._part(roles, where, role).id for role in roles}

        def cycle(
            role: str, prop: str, poses: tuple[float, ...], scale: float, half: bool
        ) -> Track:
            shift = 4 if half else 0
            # A key holds the value itself, so the swing and the bob ride on the part's rest.
            rest = self._parts[part_of[role]].rest()[prop]
            values = [rest + poses[(i + shift) % 8] * scale for i in range(9)]
            keys = tuple(Key(p * period, v) for p, v in zip(WALK_PHASES, values, strict=True))
            return Track(part_of[role], prop, keys, STEPPINGS[str(stepping)], True)

        if jointed:
            tracks = [
                cycle("thigh_l", "rotate", WALK_THIGH, forward * swing, False),
                cycle("shin_l", "rotate", WALK_SHIN, -forward * swing, False),
                cycle("thigh_r", "rotate", WALK_THIGH, forward * swing, True),
                cycle("shin_r", "rotate", WALK_SHIN, -forward * swing, True),
            ]
        else:
            leg = forward * swing * LEG_SWING
            tracks = [cycle("leg_l", "rotate", WALK_THIGH, leg, False),
                      cycle("leg_r", "rotate", WALK_THIGH, leg, True)]  # fmt: skip
        if "hip" in part_of:
            tracks.append(cycle("hip", "y", WALK_HIP, bob, False))
        arm = -forward * swing * ARM_SWING
        tracks += [
            cycle(role, "rotate", WALK_THIGH, arm, role == "arm_r")
            for role in ("arm_l", "arm_r")
            if role in part_of
        ]
        return tracks

    def _idle(self, item: dict[str, object], where: str) -> Track:
        only(item, where, {"do", "part", "period_s", "amount"})
        part = self._part(item, where)
        period = number(item.get("period_s", 3.0), f"{where}.period_s")
        amount = number(item.get("amount", 0.015), f"{where}.amount")
        if not 0.5 <= period <= 20 or not 0 < amount <= 0.2:
            raise SceneError(f"{where}: period_s must be 0.5 to 20 and amount above 0 to 0.2")
        keys = (Key(0.0, 1.0), Key(period / 2, 1 + amount), Key(period, 1.0))
        return Track(part.id, "scale_y", keys, STEPPINGS["twos"], True)

    def _lipsync(self, item: dict[str, object], where: str) -> Track:
        only(item, where, {"do", "part", "at", "lead_frames", "cues"})
        part = self._part(item, where)
        cues = read_cues(item.get("cues"), f"{where}.cues")
        missing = sorted({cue.mouth for cue in cues} - set(part.swaps))
        missing += [m for m in BASIC_MOUTHS if m not in part.swaps and m not in missing]
        if missing:
            raise SceneError(
                f"{where}: part {part.id} has no mouth drawing {', '.join(sorted(missing))}; "
                "name its swaps A to F, with G, H and X as it has them"
            )
        at = number(item.get("at", 0), f"{where}.at")
        self._inside(at + cues[-1].end, f"{where}: the last cue")
        lead = item.get("lead_frames", 1)
        if isinstance(lead, bool) or not isinstance(lead, int):
            raise SceneError(f"{where}.lead_frames must be a whole number, got {lead!r}")
        rest = "X" if "X" in part.swaps else "A"
        keys = MouthTiming(self._fps, lead).keys(cues, self._inside(at, f"{where}.at"), rest)
        return Track(part.id, "swap", keys, stepping=STEPPINGS["ones"])

    def _exposure(self, item: dict[str, object], where: str) -> Track:
        """An exposure sheet: each drawing held its frames in order, looped to `end` if asked."""
        only(item, where, {"do", "part", "start", "end", "sheet", "loop"})
        part = self._part(item, where)
        rows = item.get("sheet")
        if not isinstance(rows, list) or not rows:
            raise SceneError(f"{where}.sheet must be a non-empty list of [drawing, frames] rows")
        sheet: list[tuple[str, int]] = []
        for index, row in enumerate(rows):
            here = f"{where}.sheet[{index}]"
            if not isinstance(row, list) or len(row) != 2:
                raise SceneError(f"{here} must be [drawing, frames], got {row!r}")
            drawing, frames = row
            if drawing not in part.swaps:
                raise SceneError(f"{here}: part {part.id} has no drawing {drawing!r}")
            if isinstance(frames, bool) or not isinstance(frames, int) or not 1 <= frames <= 240:
                raise SceneError(f"{here}: frames must be a whole number 1 to 240, got {frames!r}")
            sheet.append((str(drawing), frames))
        loop = item.get("loop", False)
        if not isinstance(loop, bool):
            raise SceneError(f"{where}.loop must be true or false, got {loop!r}")
        start = round(
            self._inside(number(item.get("start", 0), f"{where}.start"), f"{where}.start")
            * self._fps
        )
        end = round(
            self._inside(number(item.get("end", self._duration), f"{where}.end"), f"{where}.end")
            * self._fps
        )
        if end <= start:
            raise SceneError(f"{where}: end must come after start")
        length = sum(frames for _, frames in sheet)
        if not loop and start + length > end:
            raise SceneError(
                f"{where}: the sheet runs {length} frames from frame {start}, past frame {end}"
            )
        keys = [] if start == 0 else [Key(0.0, str(part.swap_default))]
        frame = start
        while frame < end:
            for drawing, frames in sheet:
                if frame >= end:
                    break
                keys.append(Key(float(frame / self._fps), drawing))
                frame += frames
            if not loop:
                break
        return Track(part.id, "swap", _without_repeats(keys), stepping=STEPPINGS["ones"])


def _without_repeats(keys: list[Key]) -> tuple[Key, ...]:
    """Drops a key that repeats the drawing before it; a swap holds its drawing anyway."""
    kept: list[Key] = []
    for key in keys:
        if not kept or kept[-1].v != key.v:
            kept.append(key)
    return tuple(kept)
