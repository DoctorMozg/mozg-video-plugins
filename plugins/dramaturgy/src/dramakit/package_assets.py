"""CHR-013 and CHR-016: what an asset points at exists, and a picture made reaches a shot."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import Asset, Package
from dramakit.package_ids import Reference, dangling
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# How many of the assets that wait for one another one message names.
_NAMED = 8
_KINDS = "character, look, location or prop"
_SUBJECTS = "characters[].id, locations[].id, props[].id and characters[].looks[].id"
_NOT_A_SUBJECT = f"is no {_KINDS} of the package"
_NO_ASSET = "the package lists no asset"


class _FrameWords(NamedTuple):
    """How a message calls the frame, the field of the shot that names it and what the shot does."""

    which: str
    field: str
    on: str
    does: str


_FIRST = _FrameWords("first", "first_frame", "opens on", "opens")
_LAST = _FrameWords("last", "last_frame", "ends on", "closes")


def asset_graph(subject: Subject) -> list[Issue]:
    """CHR-013: the subject and the assets an asset starts from exist, and none waits for itself."""
    package = subject.package
    if not package.assets:
        raise Unavailable(_NO_ASSET)
    issues = [*dangling(_references(package)), *_stuck(package.assets)]
    LOG.debug("%s: %d faults among %d assets", package.package_id, len(issues), len(package.assets))
    return issues


def asset_subjects(subject: Subject) -> list[Issue]:
    """CHR-016: a picture that is to be made shows a subject, is the start of another picture or is
    a frame a shot opens or closes on. A source photo reaches a shot only as the start of another
    picture, whatever subject it names.
    """
    package = subject.package
    plates = [
        (place, asset)
        for place, asset in enumerate(package.assets)
        if asset.source is Provision.GENERATE
    ]
    if not plates:
        raise Unavailable("no asset of the package is to be generated")
    parents = {name for asset in package.assets for name in asset.depends_on}
    opened = _opened(package)
    issues: list[Issue] = []
    for place, asset in plates:
        if asset.id in parents or (asset.subject_id is not None and not asset.is_source_photo):
            continue
        if asset.is_source_photo:
            issues.append(_unused_photo(place, asset))
        elif not asset.is_frame:
            issues.append(_unreached(place, asset))
        elif opened is not None and asset.id not in opened:
            issues.append(_unopened(place, asset))
    LOG.debug("%d of %d plates reach no shot", len(issues), len(plates))
    return issues


def _opened(package: Package) -> set[str] | None:
    """The frames the shots open or close on, or None before the shots are written."""
    try:
        shots = package.shots
    except Unavailable as unwritten:
        LOG.debug("frames wait for the shots: %s", unwritten)
        return None
    named = (name for shot in shots for name in (shot.first_frame, shot.last_frame))
    return {name for name in named if name is not None}


def making_order(assets: Sequence[Asset]) -> tuple[list[int], list[int]]:
    """The places of the assets to generate in the order the plan makes them, and of those that
    never come; a parent that is supplied or is no asset counts as made.
    """
    generated = {asset.id for asset in assets if asset.source is Provision.GENERATE}
    waiting = [place for place, asset in enumerate(assets) if asset.source is Provision.GENERATE]
    made: set[str] = set()
    order: list[int] = []
    while True:
        ready = next(
            (
                place
                for place in waiting
                if all(each in made or each not in generated for each in assets[place].depends_on)
            ),
            None,
        )
        if ready is None:
            return order, waiting
        waiting.remove(ready)
        order.append(ready)
        made.add(assets[ready].id)


def _references(package: Package) -> Iterator[Reference]:
    assets = tuple(asset.id for asset in package.assets)
    subjects = (
        *(each.id for each in package.characters),
        *(each.id for each in package.locations),
        *(each.id for each in package.props),
        *(look.id for each in package.characters for look in each.looks),
    )
    for index, asset in enumerate(package.assets):
        lead = f"Asset {shown(asset.id)}"
        for place, needed in enumerate(asset.depends_on):
            yield Reference(
                f"assets[{index}].depends_on[{place}]",
                f"{lead} depends on the asset",
                needed,
                assets,
                "assets[].id",
            )
        if asset.subject_id is not None:
            yield Reference(
                f"assets[{index}].subject_id",
                f"{lead} shows",
                asset.subject_id,
                subjects,
                _SUBJECTS,
                _NOT_A_SUBJECT,
            )


def _stuck(assets: Sequence[Asset]) -> list[Issue]:
    _, waiting = making_order(assets)
    if not waiting:
        return []
    names = [shown(assets[place].id) for place in waiting]
    listed = ", ".join(names[:_NAMED]) + (
        f" and {len(names) - _NAMED} more" if len(names) > _NAMED else ""
    )
    message = (
        f"The asset {listed} waits for itself, so it can never be made."
        if len(names) == 1
        else f"The assets {listed} wait for one another, so none of them can be made first."
    )
    return [
        Issue(
            f"assets[{place}].depends_on",
            message,
            f"assets[{place}].depends_on is {_listed(assets[place].depends_on)}; {listed} each "
            "wait, directly or through the assets between, for another of them",
            FixKind.CREATIVE,
            "Take a depends_on out of the circle, so that every asset follows the assets it "
            "starts from.",
        )
        for place in waiting
    ]


def _listed(names: Sequence[str]) -> str:
    return ", ".join(shown(each) for each in names) or "empty"


def _unreached(place: int, asset: Asset) -> Issue:
    return Issue(
        f"assets[{place}].subject_id",
        f"Asset {shown(asset.id)} is to be generated and shows no {_KINDS}, "
        "and no asset starts from it, so no shot is sent its picture.",
        f"assets[{place}].subject_id is not set and no assets[].depends_on lists "
        f"{shown(asset.id)}; a shot is sent the assets of the subjects it shows",
        FixKind.CREATIVE,
        f"Set subject_id to the {_KINDS} the picture shows, or take the asset out.",
    )


def _unused_photo(place: int, asset: Asset) -> Issue:
    return Issue(
        f"assets[{place}].kind",
        f"The source photo {shown(asset.id)} is to be generated, and no asset starts from it, "
        "so no shot is sent its picture.",
        f"assets[{place}] has kind {shown(asset.kind)} and no assets[].depends_on lists "
        f"{shown(asset.id)}; a source photo is sent only to the assets that start from it",
        FixKind.CREATIVE,
        "List the photo in the depends_on of the plate drawn from it, or take the asset out.",
    )


def _unopened(place: int, asset: Asset) -> Issue:
    """A frame names no subject by design (SHT-056), so only a shot that opens or closes on it
    uses it.
    """
    words = _LAST if asset.is_last_frame else _FIRST
    return Issue(
        f"assets[{place}]",
        f"The {words.which} frame {shown(asset.id)} is to be generated and no shot {words.on} it, "
        "so its picture is paid for and never used.",
        f"assets[{place}] has kind {shown(asset.kind)} and no shots[].{words.field} names "
        f"{shown(asset.id)}",
        FixKind.CREATIVE,
        f"Name the frame in {words.field} of the shot it {words.does}, or take the asset out.",
    )
