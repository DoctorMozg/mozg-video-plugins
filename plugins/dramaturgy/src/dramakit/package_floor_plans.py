"""CHR-035: a floor plan names its pieces and cameras once, each piece stands for a prop or a
character the package has, each camera looks somewhere, and a view drawn over a camera names one
of its place's plan.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.blockout_scene import ISO_VIEW
from dramakit.findings import FixKind, Issue
from dramakit.floor_plan import FloorPlan, PieceKind
from dramakit.package import Package
from dramakit.package_ids import IdGroup, Reference, dangling, repeated
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def floor_plans(subject: Subject) -> list[Issue]:
    """The renderer names a picture by its camera, and the export finds a view's blockout by it,
    so an id used twice or naming nothing draws or sends the wrong picture."""
    package = subject.package
    planned = [
        (index, place.floor_plan)
        for index, place in enumerate(package.locations)
        if place.floor_plan is not None
    ]
    drawn_over = [
        _DrawnOver(index, asset.id, asset.subject_id, asset.place_view.plan_camera)
        for index, asset in enumerate(package.assets)
        if asset.place_view is not None and asset.place_view.plan_camera is not None
    ]
    if not planned and not drawn_over:
        raise Unavailable("no location has a floor plan and no view names a plan camera")
    issues = [
        *(issue for index, plan in planned for issue in _plan_issues(package, index, plan)),
        *dangling(_plan_cameras(package, drawn_over)),
    ]
    LOG.debug(
        "%s: %d floor plans, %d views over a plan camera, %d findings",
        package.package_id,
        len(planned),
        len(drawn_over),
        len(issues),
    )
    return issues


def _plan_issues(package: Package, index: int, plan: FloorPlan) -> Iterator[Issue]:
    at = f"locations[{index}].floor_plan"
    yield from repeated(
        [
            IdGroup(f"{at}.pieces", "piece", plan.pieces),
            IdGroup(f"{at}.cameras", "camera", plan.cameras),
        ],
        "the pieces and cameras of the plan together",
    )
    characters = tuple(each.id for each in package.characters)
    props = tuple(each.id for each in package.props)
    yield from dangling(
        Reference(
            f"{at}.pieces[{place}].of",
            f"The {piece.kind.value} {shown(piece.id)} of the floor plan stands for",
            piece.of,
            characters if piece.kind is PieceKind.PERSON else props,
            "characters[].id" if piece.kind is PieceKind.PERSON else "props[].id",
            "is no character of the package"
            if piece.kind is PieceKind.PERSON
            else "is no prop of the package",
        )
        for place, piece in enumerate(plan.pieces)
        if piece.of is not None
    )
    for place, camera in enumerate(plan.cameras):
        path = f"{at}.cameras[{place}]"
        if camera.id == ISO_VIEW:
            yield Issue(
                f"{path}.id",
                f"The camera id {shown(ISO_VIEW)} is the name of the isometric view of every "
                "blockout.",
                f"{path}.id is {shown(ISO_VIEW)}",
                FixKind.CREATIVE,
                "Give the camera another id, and point the views that name it at the new one.",
            )
        if camera.at == camera.looks_at:
            yield Issue(
                f"{path}.looks_at",
                f"The camera {shown(camera.id)} looks at the point it stands on, so it has no "
                "direction.",
                f"{path}.at and {path}.looks_at are both ({camera.at.x_m}, {camera.at.y_m}, "
                f"{camera.at.z_m})",
                FixKind.CREATIVE,
                "Set looks_at to the point the camera is aimed at.",
            )


class _DrawnOver(NamedTuple):
    """A view asset drawn over a camera of its place's floor plan."""

    place: int
    asset_id: str
    place_id: str | None
    camera: str


def _plan_cameras(package: Package, drawn_over: list[_DrawnOver]) -> Iterator[Reference]:
    for each in drawn_over:
        location = package.location(each.place_id or "")
        plan = None if location is None else location.floor_plan
        yield Reference(
            f"assets[{each.place}].place_view.plan_camera",
            f"The view {shown(each.asset_id)} is drawn over the plan camera",
            each.camera,
            () if plan is None else tuple(camera.id for camera in plan.cameras),
            "the cameras of its location's floor_plan"
            if plan is not None
            else "its location, which has no floor_plan,",
            "is no camera of its location's floor plan",
        )
