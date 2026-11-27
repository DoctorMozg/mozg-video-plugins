"""The scene a blockout draws: a floor plan as grey-box geometry and cameras in three.js terms.

three.js puts y up, so a plan point (x east, y north, z up) becomes (x, z, -y): north is -z.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from enum import StrEnum

from dramakit.export_frame import Frame
from dramakit.floor_plan import FloorPlan, PieceKind, PlanCamera, PlanPiece, PlanPoint

LOG = logging.getLogger(__name__)

Vec3 = tuple[float, float, float]

# Flat colours, far apart in hue, so a judge and a pixel test can tell the kinds apart.
COLOURS: dict[PieceKind, str] = {
    PieceKind.WALL: "#8a8f98",
    PieceKind.DOOR: "#8b5a2b",
    PieceKind.WINDOW: "#9fd3f0",
    PieceKind.FURNITURE: "#d98c3a",
    PieceKind.FITTING: "#b9a37a",
    PieceKind.PLANT: "#4f9a4a",
    PieceKind.PERSON: "#c8423c",
}
# Kinds whose front matters to a shot, so the box carries a dark mark on its front face.
_FRONTED = frozenset({PieceKind.FURNITURE, PieceKind.PERSON})
# 35 mm equivalence is matched on the diagonal of a 36 x 24 mm frame, so it holds in portrait too.
_FULL_FRAME_DIAGONAL_MM = math.hypot(36.0, 24.0)
# The camera height and lens of the views added when the plan gives fewer than two cameras.
_EYE_HEIGHT_M = 1.6
_ADDED_LENS_MM = 24.0
_MIN_EYE_VIEWS = 2
_UP: Vec3 = (0.0, 1.0, 0.0)
_NORTH: Vec3 = (0.0, 0.0, -1.0)
# Isometric: equal foreshortening of the three axes, seen from the south-west and above.
_ISO_DIRECTION: Vec3 = (-1.0 / math.sqrt(3), 1.0 / math.sqrt(3), 1.0 / math.sqrt(3))
_ISO_MARGIN = 1.08
# The id, and the file name, of the isometric view of every blockout; no plan camera takes it.
ISO_VIEW = "iso"
# The blockouts of a place lie in this folder beside the package, one PNG per view.
BLOCKOUT_FOLDER = "blockouts"


def blockout_file(place_id: str, view_id: str) -> str:
    """Where the blockout of one view of a place lies, relative to the folder of its package."""
    return f"{BLOCKOUT_FOLDER}/{place_id}/{view_id}.png"


class ViewKind(StrEnum):
    ISO = "iso"
    EYE = "eye"


@dataclass(frozen=True, kw_only=True)
class Box:
    id: str
    kind: PieceKind
    centre: Vec3
    # Width across the piece, height, and depth front to back.
    size: Vec3
    # Turn about the up axis in degrees, counter-clockwise seen from above, as three.js turns.
    turn_deg: float
    colour: str
    marks_front: bool


@dataclass(frozen=True, kw_only=True)
class View:
    id: str
    kind: ViewKind
    position: Vec3
    target: Vec3
    up: Vec3
    width: int
    height: int
    # A perspective view has a vertical field of view; the isometric one a half height in metres.
    vertical_fov_deg: float | None = None
    half_height_m: float | None = None

    @property
    def file_name(self) -> str:
        return f"{self.id}.png"

    def as_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "position": self.position,
            "target": self.target,
            "up": self.up,
            "width": self.width,
            "height": self.height,
            "vertical_fov_deg": self.vertical_fov_deg,
            "half_height_m": self.half_height_m,
        }


@dataclass(frozen=True, kw_only=True)
class Scene:
    width_m: float
    depth_m: float
    boxes: tuple[Box, ...]
    views: tuple[View, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "floor": {"width_m": self.width_m, "depth_m": self.depth_m},
            "boxes": [
                {
                    "id": box.id,
                    "centre": box.centre,
                    "size": box.size,
                    "turn_deg": box.turn_deg,
                    "colour": box.colour,
                    "marks_front": box.marks_front,
                }
                for box in self.boxes
            ],
        }


def to_scene(point: PlanPoint) -> Vec3:
    return (point.x_m, point.z_m, -point.y_m)


def box_of(piece: PlanPiece) -> Box:
    return Box(
        id=piece.id,
        kind=piece.kind,
        centre=(piece.x_m, piece.z_m + piece.height_m / 2, -piece.y_m),
        size=(piece.width_m, piece.height_m, piece.depth_m),
        # The plan turns clockwise from north; three.js turns counter-clockwise from above.
        turn_deg=-piece.facing_deg,
        colour=COLOURS[piece.kind],
        marks_front=piece.kind in _FRONTED,
    )


def vertical_fov_deg(lens_mm: float, frame: Frame) -> float:
    """The vertical field of view of a 35 mm equivalent lens on a frame of any shape."""
    if lens_mm <= 0:
        raise ValueError(f"a lens is a positive number of millimetres, got {lens_mm}")
    half_diagonal = math.atan(_FULL_FRAME_DIAGONAL_MM / (2 * lens_mm))
    share = frame.height / math.hypot(frame.width, frame.height)
    return math.degrees(2 * math.atan(math.tan(half_diagonal) * share))


def up_for(position: Vec3, target: Vec3) -> Vec3:
    """Up is the sky, except for a camera looking straight up or down, where it is north."""
    look = _unit(_minus(target, position))
    return _NORTH if abs(look[1]) > 0.999 else _UP


def eye_view(camera: PlanCamera, frame: Frame) -> View:
    position, target = to_scene(camera.at), to_scene(camera.looks_at)
    if position == target:
        raise ValueError(f"camera {camera.id} looks at the point it stands on")
    return View(
        id=camera.id,
        kind=ViewKind.EYE,
        position=position,
        target=target,
        up=up_for(position, target),
        width=frame.width,
        height=frame.height,
        vertical_fov_deg=vertical_fov_deg(camera.lens_mm, frame),
    )


def added_cameras(plan: FloorPlan) -> tuple[PlanCamera, ...]:
    """Cameras from the middle of the south and the west edge, until the plan has two views."""
    centre = PlanPoint(x_m=plan.width_m / 2, y_m=plan.depth_m / 2, z_m=1.2)
    edges = (
        ("from-south", PlanPoint(x_m=plan.width_m / 2, y_m=0.0, z_m=_EYE_HEIGHT_M)),
        ("from-west", PlanPoint(x_m=0.0, y_m=plan.depth_m / 2, z_m=_EYE_HEIGHT_M)),
    )
    taken = {camera.id for camera in plan.cameras}
    wanted = max(0, _MIN_EYE_VIEWS - len(plan.cameras))
    added = [
        PlanCamera(id=name, at=at, looks_at=centre, lens_mm=_ADDED_LENS_MM)
        for name, at in edges
        if name not in taken
    ][:wanted]
    if added:
        LOG.info("the plan gives %d camera(s); added %s", len(plan.cameras), [c.id for c in added])
    return tuple(added)


def iso_view(plan: FloorPlan, frame: Frame) -> View:
    """An orthographic view from the south-west that holds the whole floor and every piece."""
    width, height = max(frame.width, frame.height), min(frame.width, frame.height)
    top = max((piece.z_m + piece.height_m for piece in plan.pieces), default=0.0)
    low = (0.0, 0.0, -plan.depth_m)
    high = (plan.width_m, top, 0.0)
    target: Vec3 = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
    right = _unit(_cross(_minus((0.0, 0.0, 0.0), _ISO_DIRECTION), _UP))
    up = _cross(right, _minus((0.0, 0.0, 0.0), _ISO_DIRECTION))
    corners = [
        (x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])
    ]
    across = max(abs(_dot(_minus(corner, target), right)) for corner in corners)
    down = max(abs(_dot(_minus(corner, target), up)) for corner in corners)
    distance = 2 * (math.hypot(plan.width_m, plan.depth_m) + top)
    return View(
        id=ISO_VIEW,
        kind=ViewKind.ISO,
        position=_plus(target, _scale(_ISO_DIRECTION, distance)),
        target=target,
        up=_UP,
        width=width,
        height=height,
        half_height_m=_ISO_MARGIN * max(down, across * height / width),
    )


def build_scene(plan: FloorPlan, frame: Frame) -> Scene:
    """The boxes of the plan, an isometric view, and an eye-level view for each camera."""
    cameras = (*plan.cameras, *added_cameras(plan))
    return Scene(
        width_m=plan.width_m,
        depth_m=plan.depth_m,
        boxes=tuple(box_of(piece) for piece in plan.pieces),
        views=(iso_view(plan, frame), *(eye_view(camera, frame) for camera in cameras)),
    )


def _minus(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _plus(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, by: float) -> Vec3:
    return (a[0] * by, a[1] * by, a[2] * by)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vec3) -> Vec3:
    length = math.sqrt(_dot(a, a))
    return _scale(a, 1 / length)
