"""What a camera of a floor plan cannot see of the openings its place's light comes through.

One light sentence of a place went into every view of it and drew its door and window behind the
subject in views turned away from them (one 12-shot ad, 2026-11-14); naming them as out of view is
the plan's answer, and that it holds is UNTESTED.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.blockout_scene import vertical_fov_deg
from dramakit.export_frame import Frame, FrameError, frame_of
from dramakit.export_text import capitalised, prop_called, tokens_phrase
from dramakit.floor_plan import PieceKind, PlanCamera, PlanPiece
from dramakit.package import Location, Package
from dramakit.place_view import PlaceView

LOG = logging.getLogger(__name__)

# The pieces a place's light comes through, which a sentence of light names.
_OPENINGS = (PieceKind.DOOR, PieceKind.WINDOW)


@dataclass(frozen=True)
class Sight:
    """A camera of a place's floor plan, the words its picture is lit by and the frame it fills."""

    place: Location
    camera: PlanCamera
    light_words: str
    frame: Frame


def film_frame(package: Package) -> Frame | None:
    """The film's frame for the width of view; a brief without one has its problem told where the
    export reads the size, and gets no sight."""
    try:
        return frame_of(package.brief.resolution, package.brief.aspect_ratio)
    except FrameError:
        return None


def unseen_from(package: Package, asset_id: str | None) -> tuple[str, ...]:
    """The openings the plan camera of a view asset misses, in the film's frame."""
    frame = film_frame(package)
    sight = None if frame is None else sight_of(package, asset_id, frame)
    return () if sight is None else unseen_openings(package, sight)


def sight_of(package: Package, asset_id: str | None, frame: Frame) -> Sight | None:
    """The plan camera a view asset is drawn over, with the light it is drawn in; none for an
    asset that is no view, names no plan camera or is of a place with no floor plan."""
    asset = next((each for each in package.assets if each.id == asset_id), None)
    if asset is None or asset.place_view is None or asset.place_view.plan_camera is None:
        return None
    place = package.location(asset.subject_id or "")
    if place is None or place.floor_plan is None:
        return None
    camera = place.floor_plan.camera(asset.place_view.plan_camera)
    if camera is None:
        return None
    return Sight(place, camera, _light_words(place, asset.place_view), frame)


def _light_words(place: Location, view: PlaceView) -> str:
    """The words the picture is lit by: the view's own light, else the place's."""
    if view.light is not None:
        return view.light
    return " ".join([place.lighting or "", *(each.source for each in place.light)])


def unseen_openings(package: Package, sight: Sight) -> tuple[str, ...]:
    """The doors and windows the light words name that lie outside the camera's picture."""
    plan = sight.place.floor_plan
    if plan is None:
        return ()
    words = sight.light_words.lower()
    unseen = tuple(
        _called(package, piece)
        for piece in plan.pieces
        if piece.kind in _OPENINGS
        and _words_of(package, piece) in words
        and not _in_view(sight.camera, piece, sight.frame)
    )
    LOG.debug("plan camera %s does not see %s", sight.camera.id, ", ".join(unseen) or "nothing")
    return unseen


def out_of_view(names: Sequence[str]) -> list[str]:
    """One sentence that keeps the openings out of the picture and their light in it."""
    if not names:
        return []
    many = len(names) > 1
    return [
        f"{capitalised(tokens_phrase(names))} "
        f"{'are' if many else 'is'} out of view, behind or beside the camera: "
        f"{'their' if many else 'its'} light falls into the picture, but "
        f"{'they do' if many else 'it does'} not appear in it."
    ]


def _words_of(package: Package, piece: PlanPiece) -> str:
    """How light words name a piece: its prop's name, else its id with spaces."""
    prop = None if piece.of is None else package.prop(piece.of)
    return (piece.id.replace("-", " ") if prop is None else prop.name).lower()


def _called(package: Package, piece: PlanPiece) -> str:
    prop = None if piece.of is None else package.prop(piece.of)
    return prop_called(piece.id.replace("-", " ") if prop is None else prop.name)


def _in_view(camera: PlanCamera, piece: PlanPiece, frame: Frame) -> bool:
    """Whether any of the piece's footprint falls within the camera's width of view, seen from
    above; a piece the camera stands in counts as seen."""
    ahead = (camera.looks_at.x_m - camera.at.x_m, camera.looks_at.y_m - camera.at.y_m)
    toward = (piece.x_m - camera.at.x_m, piece.y_m - camera.at.y_m)
    distance = math.hypot(*toward)
    if distance == 0 or math.hypot(*ahead) == 0:
        return True
    off = abs(math.atan2(_cross(ahead, toward), _dot(ahead, toward)))
    reach = math.atan2(max(piece.width_m, piece.depth_m) / 2, distance)
    return off - reach <= math.radians(_horizontal_fov_deg(camera.lens_mm, frame)) / 2


def _horizontal_fov_deg(lens_mm: float, frame: Frame) -> float:
    half_vertical = math.radians(vertical_fov_deg(lens_mm, frame)) / 2
    return math.degrees(2 * math.atan(math.tan(half_vertical) * frame.width / frame.height))


def _cross(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _dot(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1]
