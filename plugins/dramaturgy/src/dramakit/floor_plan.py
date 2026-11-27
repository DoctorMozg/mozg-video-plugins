"""The floor plan of a place: upright boxes and cameras in metres, as the package writes them."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from dramakit.fields import Fields


class PieceKind(StrEnum):
    WALL = "wall"
    DOOR = "door"
    WINDOW = "window"
    FURNITURE = "furniture"
    FITTING = "fitting"
    PLANT = "plant"
    PERSON = "person"


@dataclass(frozen=True, kw_only=True)
class PlanPoint:
    """x east and y north of the south-west corner of the floor, z above the floor."""

    x_m: float
    y_m: float
    z_m: float


@dataclass(frozen=True, kw_only=True)
class PlanPiece:
    """An upright box; x and y are the centre of its footprint, z the height of its bottom."""

    id: str
    kind: PieceKind
    # The prop the piece is, or the character a person piece stands for.
    of: str | None = None
    x_m: float
    y_m: float
    z_m: float = 0.0
    width_m: float
    depth_m: float
    height_m: float
    # Where its front looks, clockwise from north.
    facing_deg: float = 0.0


@dataclass(frozen=True, kw_only=True)
class PlanCamera:
    id: str
    at: PlanPoint
    looks_at: PlanPoint
    lens_mm: float


@dataclass(frozen=True, kw_only=True)
class FloorPlan:
    width_m: float
    depth_m: float
    pieces: tuple[PlanPiece, ...]
    cameras: tuple[PlanCamera, ...] = ()

    def camera(self, camera_id: str) -> PlanCamera | None:
        return next((camera for camera in self.cameras if camera.id == camera_id), None)


def _point(fields: Fields) -> PlanPoint:
    return PlanPoint(x_m=fields.number("x_m"), y_m=fields.number("y_m"), z_m=fields.number("z_m"))


def _piece(fields: Fields) -> PlanPiece:
    return PlanPiece(
        id=fields.text("id"),
        kind=fields.choice("kind", PieceKind),
        of=fields.maybe_text("of"),
        x_m=fields.number("x_m"),
        y_m=fields.number("y_m"),
        z_m=fields.maybe_number("z_m") or 0.0,
        width_m=fields.number("width_m"),
        depth_m=fields.number("depth_m"),
        height_m=fields.number("height_m"),
        facing_deg=fields.maybe_number("facing_deg") or 0.0,
    )


def _camera(fields: Fields) -> PlanCamera:
    return PlanCamera(
        id=fields.text("id"),
        at=fields.item("at", _point),
        looks_at=fields.item("looks_at", _point),
        lens_mm=fields.number("lens_mm"),
    )


def read_floor_plan(fields: Fields) -> FloorPlan:
    return FloorPlan(
        width_m=fields.number("width_m"),
        depth_m=fields.number("depth_m"),
        pieces=fields.items("pieces", _piece),
        cameras=fields.items("cameras", _camera),
    )
