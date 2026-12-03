"""A stage checked the way a viewer meets its faults, before any render: objects that never show,
a camera inside a set piece, a solid through a card's drawing, floating, sunken or overlapping
objects, odd scale, blown or crushed exposure, blank frames and page errors."""

from __future__ import annotations

import io
import logging
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, NamedTuple

import numpy as np
from PIL import Image

from animkit.errors import AnimError, GraphicsError
from animkit.frame_samples import event_frames
from animkit.graphics import GraphicsRenderer, PageJob, frame_count
from animkit.nodes import NodeTree
from animkit.render import StageRenderer
from animkit.stage_model import Stage, StageObject

LOG = logging.getLogger(__name__)

INSPECT = "window.__stage3d.view.inspect()"
CROSS_CARDS = "window.__stage3d.view.crossCards()"
# Below this share of the frame an object is a speck a viewer will not read.
MIN_SHARE = 0.0005
CLOSE_M = 0.3
OVERLAP_M = 0.02
TOUCH_M = 0.02
SCALE_RATIO = 30.0
FLAT_STD = 1.0
# Clipped means every channel saturated: the tone map's shoulder alone stays below 255.
CLIPPED, CRUSHED = 255, 5
# Judgement values, not yet calibrated on real stages (UNTESTED).
CLIPPED_SHARE, CRUSHED_SHARE = 0.02, 0.05
BACKDROP_SLACK = 2

Level = Literal["fault", "warning"]
Coverage = Literal["sampled", "every frame", "unavailable"]


class StageProbeError(AnimError):
    """The probe could not run; the message says why."""


@dataclass(frozen=True)
class Finding:
    level: Level
    code: str
    message: str
    at: float | None = None

    def line(self) -> str:
        when = "" if self.at is None else f"{self.at:.3f} s  "
        return f"{self.level:7s} {self.code:10s} {when}{self.message}"


Point2 = tuple[float, float]


def turned(point: Point2, yaw: float, pivot: Point2) -> Point2:
    """A ground point turned by yaw degrees about pivot, as three.js turns an object about y."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    dx, dz = point[0] - pivot[0], point[1] - pivot[1]
    return pivot[0] + dx * c + dz * s, pivot[1] - dx * s + dz * c


def spread(corners: Sequence[Point2], axis: Point2) -> tuple[float, float]:
    reach = [x * axis[0] + z * axis[1] for x, z in corners]
    return min(reach), max(reach)


class Box(NamedTuple):
    """An object's box before its yaw, the yaw in degrees and the ground point it turns about."""

    low: tuple[float, float, float]
    high: tuple[float, float, float]
    yaw: float = 0.0
    pivot: Point2 = (0.0, 0.0)

    @property
    def height(self) -> float:
        return self.high[1] - self.low[1]

    def footprint(self) -> list[Point2]:
        (x0, _, z0), (x1, _, z1) = self.low, self.high
        return [turned(c, self.yaw, self.pivot) for c in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))]

    def across(self, other: Box) -> float:
        """How far one footprint must move to leave the other; 0 or less when they are apart."""
        mine, theirs = self.footprint(), other.footprint()
        units: tuple[Point2, Point2] = ((1.0, 0.0), (0.0, 1.0))
        axes = [turned(a, yaw, (0.0, 0.0)) for yaw in (self.yaw, other.yaw) for a in units]
        depths = []
        for axis in axes:
            a, b = spread(mine, axis), spread(theirs, axis)
            # The escape distance, so a flat card inside a box is as deep as it stands in.
            depths.append(min(a[1] - b[0], b[1] - a[0]))
        return min(depths)

    def overlap(self, other: Box) -> tuple[float, float]:
        """The depth across the ground and the shared height."""
        return self.across(other), min(self.high[1], other.high[1]) - max(self.low[1], other.low[1])

    def footprint_meets(self, other: Box) -> bool:
        return self.across(other) > 0

    def distance_to(self, point: tuple[float, float, float]) -> float:
        x, z = turned((point[0], point[2]), -self.yaw, self.pivot)
        gaps = [
            max(self.low[i] - v, 0.0, v - self.high[i]) for i, v in ((0, x), (1, point[1]), (2, z))
        ]
        return math.hypot(*gaps)


@dataclass(frozen=True)
class ObjectView:
    id: str
    box: Box
    in_view: bool
    pixels: int
    # The world axis-aligned box after yaw and tilt: min x, y, z then max x, y, z.
    world: tuple[float, ...] = ()


@dataclass(frozen=True)
class CardCrossing:
    """A solid through a card's drawing: the first card pixel (column, row) and world point."""

    card: str
    object: str
    pixel: tuple[int, int]
    point: tuple[float, float, float]


@dataclass(frozen=True)
class CameraIn:
    """The camera against a solid whose box holds it: shut in by its faces, and the nearest one."""

    inside: bool
    clearance: float


@dataclass(frozen=True)
class Moment:
    t: float
    near: float
    camera: tuple[float, float, float]
    centre: tuple[str, float] | None
    objects: tuple[ObjectView, ...]
    frame_px: int
    png: bytes | None = None
    # Pairs of solids whose triangles cross; None when not measured, which keeps the box test.
    crossing: frozenset[frozenset[str]] | None = None
    # Solids through a card's drawing; None when not measured, which keeps the box test.
    card_crossing: tuple[CardCrossing, ...] | None = None
    # The camera against each solid whose box holds it; None when not measured, which keeps the
    # box test.
    camera_in: Mapping[str, CameraIn] | None = None


@dataclass(frozen=True)
class MomentBoxes:
    t: float
    objects: tuple[tuple[str, tuple[float, ...]], ...]
    crossing: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ProbeReport:
    findings: tuple[Finding, ...]
    moments: tuple[float, ...]
    boxes: tuple[MomentBoxes, ...] = ()
    visibility_coverage: Coverage = "unavailable"
    card_coverage: Coverage = "unavailable"

    @property
    def faults(self) -> int:
        return sum(1 for finding in self.findings if finding.level == "fault")

    @property
    def warnings(self) -> int:
        return len(self.findings) - self.faults

    def as_json(self) -> dict[str, Any]:
        return {
            "moments": list(self.moments),
            "faults": self.faults,
            "warnings": self.warnings,
            "coverage": {
                "visibility": self.visibility_coverage,
                "card_crossings": self.card_coverage,
            },
            "findings": [
                {"level": f.level, "code": f.code, "at": f.at, "message": f.message}
                for f in self.findings
            ],
            "boxes": [
                {
                    "t": each.t,
                    "objects": {ident: list(world) for ident, world in each.objects},
                    "crossing": [list(pair) for pair in each.crossing],
                }
                for each in self.boxes
            ],
        }


def read_moment(value: Any, png: bytes | None) -> Moment:  # noqa: ANN401 - JSON from the page
    """One inspect() answer of the stage page (our own page, so its shape is trusted)."""
    centre = value["centre"]
    return Moment(
        t=float(value["t"]),
        near=float(value["near"]),
        camera=tuple(value["camera"]),
        centre=None if centre is None else (str(centre["id"]), float(centre["distance"])),
        objects=tuple(
            ObjectView(
                id=item["id"],
                box=Box(
                    tuple(item["box"][:3]),
                    tuple(item["box"][3:]),
                    float(item["yaw"]),
                    (float(item["pivot"][0]), float(item["pivot"][1])),
                ),
                in_view=bool(item["in_view"]),
                pixels=int(item["pixels"]),
                world=tuple(float(v) for v in item["world"]),
            )
            for item in value["objects"]
        ),
        frame_px=int(value["frame_px"]),
        png=png,
        crossing=frozenset(frozenset(pair) for pair in value["crossing"]),
        card_crossing=read_card_crossings(value["card_crossing"]),
        camera_in={
            str(item["id"]): CameraIn(
                bool(item["inside"]),
                math.inf if item["clearance"] is None else float(item["clearance"]),
            )
            for item in value["camera_in"]
        },
    )


def read_card_crossings(value: Any) -> tuple[CardCrossing, ...]:  # noqa: ANN401 - page JSON
    return tuple(
        CardCrossing(
            str(item["card"]),
            str(item["object"]),
            (int(item["pixel"][0]), int(item["pixel"][1])),
            (float(item["point"][0]), float(item["point"][1]), float(item["point"][2])),
        )
        for item in value
    )


def visibility(moments: Sequence[Moment], *, exhaustive: bool = False) -> list[Finding]:
    found: list[Finding] = []
    for index, first in enumerate(moments[0].objects):
        seen = [moment.objects[index] for moment in moments]
        shown = [view for view in seen if view.pixels > 0]
        if not shown:
            why = (
                "in view but hidden behind other objects" if first.in_view else "outside the frame"
            )
            if not all(view.in_view == first.in_view for view in seen):
                why = "outside the frame or hidden behind other objects"
            scope = (
                "never shows"
                if exhaustive
                else (f"does not show at any of {len(moments)} sampled moment(s)")
            )
            found.append(
                Finding(
                    "fault" if exhaustive else "warning", "unseen", f"{first.id} {scope}: {why}"
                )
            )
            continue
        if len(shown) < len(seen):
            gone = ", ".join(
                f"{moment.t:g} s"
                for moment, view in zip(moments, seen, strict=True)
                if not view.pixels
            )
            found.append(Finding("warning", "unseen", f"{first.id} does not show at {gone}"))
        most = max(view.pixels for view in shown)
        if most < MIN_SHARE * moments[0].frame_px:
            scope = "" if exhaustive else " at the sampled moments"
            found.append(Finding("warning", "speck", f"{first.id} shows {most} px at most{scope}"))
    return found


def camera_room(moments: Sequence[Moment]) -> list[Finding]:
    found: list[Finding] = []
    for moment in moments:
        for view in moment.objects:
            if view.box.distance_to(moment.camera) >= moment.near:
                continue
            measured = None if moment.camera_in is None else moment.camera_in.get(view.id)
            if measured is None or measured.inside:
                found.append(
                    Finding("fault", "camera", f"the camera is inside {view.id}", moment.t)
                )
            elif measured.clearance < moment.near:
                found.append(
                    Finding(
                        "fault",
                        "camera",
                        f"the camera is {measured.clearance:.2f} m from a face of {view.id}, "
                        "within the near plane",
                        moment.t,
                    )
                )
        if moment.camera[1] < moment.near:
            found.append(Finding("fault", "camera", "the camera is under the ground", moment.t))
        if moment.centre is not None and moment.centre[1] < CLOSE_M:
            name, distance = moment.centre
            found.append(
                Finding("warning", "camera", f"{name} is {distance:.2f} m from the lens", moment.t)
            )
    return found


def moving_ids(stage: Stage) -> set[str]:
    """Objects with keys and their children, directly or through another object."""
    tree = NodeTree({item.id: item.place.parent for item in stage.objects}, "object")
    keyed = {item.id for item in stage.objects if item.keys}
    return {item.id for item in stage.objects if keyed & {item.id, *tree.ancestors(item.id)}}


def holds(outer: tuple[float, ...], inner: tuple[float, ...]) -> bool:
    """Whether a world box holds another, which crosses no triangle of a shell around it."""
    return all(outer[i] <= inner[i] and inner[i + 3] <= outer[i + 3] for i in range(3))


def stands(moment: Moment, a: ObjectView, b: ObjectView, solids: set[str]) -> bool:
    """Whether a box overlap of two solids stands: their meshes cross or one box holds the other.
    A card beside a solid is judged by its drawing, as a card crossing; two cards, or a moment
    with no triangle test, keep the box test."""
    if len({a.id, b.id} & solids) == 1 and moment.card_crossing is not None:
        return False
    if moment.crossing is None or not {a.id, b.id} <= solids:
        return True
    if frozenset((a.id, b.id)) in moment.crossing:
        return True
    return holds(a.world, b.world) or holds(b.world, a.world)


def tilted(item: StageObject) -> bool:
    keyed = any(key.pitch is not None or key.roll is not None for key in item.keys)
    return bool(item.rotate[0] or item.rotate[2] or keyed)


def layout(stage: Stage, moment: Moment, subjects: set[str] | None = None) -> list[Finding]:
    """Overlaps and support gaps of the placed boxes; boxes are coarse, so these only warn.
    With `subjects`, only findings about those objects, stamped with the moment."""
    by_id = {item.id: item for item in stage.objects}
    places = {ident: item.place for ident, item in by_id.items()}
    tree = NodeTree({ident: place.parent for ident, place in places.items()}, "object")
    # A child of a tilted object tilts with it.
    hinged = {
        ident for ident in by_id if any(tilted(by_id[n]) for n in (ident, *tree.ancestors(ident)))
    }
    solids = {ident for ident, item in by_id.items() if item.kind != "card"}
    at = None if subjects is None else moment.t

    def wanted(*ids: str) -> bool:
        return subjects is None or any(ident in subjects for ident in ids)

    views = moment.objects
    found: list[Finding] = []
    for i, a in enumerate(views):
        for b in views[i + 1 :]:
            # A tilted object can swing into its own support, so only an upright pair is excused.
            related = places[a.id].support == b.id or places[b.id].support == a.id
            related = related and not {a.id, b.id} & hinged
            across, high = a.box.overlap(b.box)
            if related or min(across, high) <= OVERLAP_M or not wanted(a.id, b.id):
                continue
            if not stands(moment, a, b, solids):
                continue
            crossed = moment.crossing is not None and frozenset((a.id, b.id)) in moment.crossing
            found.append(
                Finding(
                    "warning",
                    "overlap",
                    f"{a.id} and {b.id} overlap by {across:.2f} m, {high:.2f} m high"
                    + ("; their meshes cross" if crossed else ""),
                    at,
                )
            )
    for view in views:
        place = places[view.id]
        hops = any(key.y is not None for key in by_id[view.id].keys)
        # A child that rests on nothing hangs from its parent, so ground and gap say nothing of it.
        hangs = place.parent is not None and place.rests is None
        # A tilted box's corners leave the ground about a hinge, whatever the mesh itself does.
        if place.position[1] > 0 or hops or hangs or view.id in hinged or not wanted(view.id):
            continue
        bottom = view.box.low[1]
        if bottom < -TOUCH_M:
            found.append(
                Finding("warning", "sinks", f"{view.id} sinks {-bottom:.2f} m into the ground", at)
            )
            continue
        tops = [0.0] + [
            other.box.high[1]
            for other in views
            if other is not view
            and other.box.high[1] <= bottom + TOUCH_M
            and other.box.footprint_meets(view.box)
        ]
        gap = bottom - max(tops)
        if gap > TOUCH_M:
            found.append(
                Finding(
                    "warning", "floats", f"{view.id} floats {gap:.2f} m above what is under it", at
                )
            )
    return found


def card_crossings(
    checked: Sequence[tuple[float, Sequence[CardCrossing] | None]], unit: str = "moment"
) -> list[Finding]:
    """One fault for each solid that passes through a card's drawing, at the first time checked
    that it does, with how many of the times (`unit`s) it does."""
    found: dict[tuple[str, str], list[tuple[float, CardCrossing]]] = {}
    for t, crossings in checked:
        for each in crossings or ():
            found.setdefault((each.card, each.object), []).append((t, each))
    findings: list[Finding] = []
    for (card, solid), hits in found.items():
        t, first = hits[0]
        column, row = first.pixel
        findings.append(
            Finding(
                "fault",
                "card_cross",
                f"{solid} passes through the drawing of {card} at {len(hits)} of "
                f"{len(checked)} {unit}(s), first at card pixel ({column}, {row})",
                t,
            )
        )
    return findings


def scale(moment: Moment) -> list[Finding]:
    heights = {view.id: view.box.height for view in moment.objects if view.box.height > 0}
    if len(heights) < 3:
        return []
    middle = statistics.median(heights.values())
    found: list[Finding] = []
    for name, height in heights.items():
        ratio = max(height / middle, middle / height)
        if ratio > SCALE_RATIO:
            found.append(
                Finding(
                    "warning",
                    "scale",
                    f"{name} is {height:.2f} m against a median of {middle:.2f} m; check its scale",
                )
            )
    return found


def exposure(png: bytes, at: float, background: str | None = None) -> list[Finding]:
    """Blank frames, and white or black clipping of what the scene draws (not its backdrop)."""
    pixels = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), np.int16)
    opaque = pixels[..., 3] > 0
    if not opaque.any():
        return [Finding("fault", "blank", "nothing opaque is drawn", at)]
    rgb = pixels[..., :3][opaque]
    if float(rgb.std(axis=0).max()) < FLAT_STD:
        return [Finding("fault", "blank", "the frame is one flat colour", at)]
    if background is not None and background.startswith("#"):
        backdrop = np.array([int(background[i : i + 2], 16) for i in (1, 3, 5)], np.int16)
        rgb = rgb[np.abs(rgb - backdrop).max(axis=1) > BACKDROP_SLACK]
    if not len(rgb):
        return []
    found: list[Finding] = []
    clipped = float((rgb.min(axis=1) >= CLIPPED).mean())
    crushed = float((rgb.max(axis=1) <= CRUSHED).mean())
    if clipped > CLIPPED_SHARE:
        found.append(
            Finding("warning", "exposure", f"{clipped:.0%} of the scene is clipped white", at)
        )
    if crushed > CRUSHED_SHARE:
        found.append(
            Finding("warning", "exposure", f"{crushed:.0%} of the scene is crushed black", at)
        )
    return found


def every_frame_times(stage: Stage) -> tuple[float, ...]:
    count = frame_count(stage.duration_s, stage.fps)
    return tuple(float(index / stage.fps) for index in range(count))


def probe_moments(stage: Stage) -> tuple[float, ...]:
    """First, middle and last rendered frames, plus frames around each key."""
    frames = every_frame_times(stage)
    last = len(frames) - 1
    keyed = [key.t for item in stage.objects for key in item.keys]
    keyed += [key.t for key in stage.camera.keys]
    indices = {0, last // 2, last}
    indices.update(event_frames(frames, keyed))
    return tuple(frames[index] for index in sorted(indices))


class StageProbe:
    def __init__(self, graphics: GraphicsRenderer | None = None) -> None:
        self._graphics = graphics or GraphicsRenderer()

    def probe(
        self, stage: Stage, moments: Sequence[float] | None = None, *, every_frame: bool = False
    ) -> ProbeReport:
        """The findings at `moments` (default: probe_moments); with `every_frame`, card crossings
        are checked on every frame of the take instead, with no screenshot."""
        times = tuple(moments) if moments else probe_moments(stage)
        late = [t for t in times if not 0 <= t <= stage.duration_s]
        if late:
            raise StageProbeError(
                f"moments must lie within 0 to {stage.duration_s:g} s, "
                f"got {', '.join(map(str, late))}"
            )
        job = StageRenderer(self._graphics).job(stage)
        try:
            samples = self._graphics.sample(job, times, probe=INSPECT)
        except GraphicsError as error:
            LOG.warning("stage probe: the page failed: %s", error)
            return ProbeReport((Finding("fault", "page", str(error)),), times)
        views = [read_moment(sample.probe, sample.png) for sample in samples]
        exhaustive = set(every_frame_times(stage)).issubset(times)
        sampled: Coverage = "every frame" if exhaustive else "sampled"
        if every_frame:
            cards = self._every_frame(job, stage)
            card_coverage: Coverage = (
                "unavailable" if any(finding.code == "page" for finding in cards) else "every frame"
            )
        else:
            cards = card_crossings([(view.t, view.card_crossing) for view in views])
            card_coverage = sampled
        findings = [
            *visibility(views, exhaustive=exhaustive),
            *camera_room(views),
            *layout(stage, views[0]),
            *scale(views[0]),
            *cards,
        ]
        moving = moving_ids(stage)
        if moving:
            for view in views[1:]:
                findings.extend(layout(stage, view, moving))
        for view in views:
            if view.png is not None:
                findings.extend(exposure(view.png, view.t, stage.background))
        boxes = tuple(
            MomentBoxes(
                view.t,
                tuple((each.id, each.world) for each in view.objects),
                tuple(sorted((min(pair), max(pair)) for pair in view.crossing or ())),
            )
            for view in views
        )
        report = ProbeReport(tuple(findings), times, boxes, sampled, card_coverage)
        LOG.info("stage probe: %d fault(s), %d warning(s)", report.faults, report.warnings)
        return report

    def _every_frame(self, job: PageJob, stage: Stage) -> list[Finding]:
        frames = every_frame_times(stage)
        try:
            samples = self._graphics.sample(job, frames, probe=CROSS_CARDS, screenshot=False)
        except GraphicsError as error:
            LOG.warning("stage probe: the page failed on every frame: %s", error)
            return [Finding("fault", "page", str(error))]
        LOG.info("stage probe: card crossings checked on %d frame(s)", len(frames))
        return card_crossings(
            [(t, read_card_crossings(each.probe)) for t, each in zip(frames, samples, strict=True)],
            "frame",
        )
