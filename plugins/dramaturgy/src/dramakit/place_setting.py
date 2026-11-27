"""The plates of a place a shot is sent as its setting: the view it is staged from."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.families import Families
from dramakit.package import Asset, Package, Shot
from dramakit.package_terms import CameraSide
from dramakit.place_view import PlaceAngle, PlaceSize, PlaceView
from dramakit.text import spelling_key

LOG = logging.getLogger(__name__)

# Words of the camera vocabulary that say the height; any other angle is read as eye level.
_LOW_ANGLES = ("low",)
_HIGH_ANGLES = ("high", "overhead")


@dataclass(frozen=True)
class Setting:
    """The plates of a place a shot is sent, and their view when the shot is staged from one."""

    plates: tuple[Asset, ...]
    view: PlaceView | None = None
    # Set when the shot names a view that is none of the views of its place.
    refusal: str | None = None


def setting_of(plates: Sequence[Asset], shot: Shot, families: Families) -> Setting:
    """A place with no view sends all its plates. A place with views sends one: the view the shot
    names, else the one that matches its side, size and angle, else the plate that is no view.
    """
    views = [each for each in plates if each.place_view is not None]
    if shot.place_view is not None:
        named = next((each for each in views if each.id == shot.place_view), None)
        if named is None:
            return Setting((), refusal=f"names {shot.place_view}, which is no view of its place")
        return Setting((named,), named.place_view)
    if not views:
        return Setting(tuple(plates))
    matched = next((each for each in views if _matches(each, shot, families)), None)
    if matched is not None:
        LOG.debug("shot %s is staged from the view %s", shot.id, matched.id)
        return Setting((matched,), matched.place_view)
    establishing = next((each for each in plates if each.place_view is None), plates[0])
    LOG.debug("shot %s matches no view, so it takes %s", shot.id, establishing.id)
    return Setting((establishing,))


def camera_reading(shot: Shot, families: Families) -> tuple[PlaceSize | None, PlaceAngle]:
    """The size and the angle of the camera of a shot as a view reads them."""
    camera = shot.camera
    if camera is None:
        return None, PlaceAngle.EYE
    return _size_of(camera.size, families), _angle_of(camera.angle)


def _matches(asset: Asset, shot: Shot, families: Families) -> bool:
    view = asset.place_view
    if view is None or shot.camera is None:
        return False
    side = CameraSide.A if shot.staging is None else shot.staging.camera_side
    size, angle = camera_reading(shot, families)
    return view.side is side and view.size is size and view.angle is angle


def _size_of(size: str | None, families: Families) -> PlaceSize | None:
    """A size of the vocabulary as one of the three a view has: the wide sizes of a face are wide,
    the close sizes close and every other size medium.
    """
    if size is None:
        return None
    key = spelling_key(size)
    if key in {spelling_key(word) for word in families.faces.wide_sizes}:
        return PlaceSize.WIDE
    if key in {spelling_key(word) for word in families.camera.close_sizes}:
        return PlaceSize.CLOSE
    return PlaceSize.MEDIUM


def _angle_of(angle: str | None) -> PlaceAngle:
    key = spelling_key(angle or "")
    if any(word in key for word in _LOW_ANGLES):
        return PlaceAngle.LOW
    if any(word in key for word in _HIGH_ANGLES):
        return PlaceAngle.HIGH
    return PlaceAngle.EYE


def plates_of_place(package: Package, place_id: str) -> list[Asset]:
    """The plates of a place: its assets that are not a frame, a source photo or a face view."""
    return [
        each
        for each in package.assets
        if each.subject_id == place_id
        and not each.is_frame
        and not each.is_source_photo
        and not each.is_face_view
    ]
