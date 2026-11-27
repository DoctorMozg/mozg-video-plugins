"""CHR-028: a look plate is drawn from the identity master, never from another picture of the person
in clothes.
"""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Asset, Character
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def look_sources(subject: Subject) -> list[Issue]:
    """CHR-028: a look plate that starts from a given photo of its person other than the master,
    or from the plate of another look, takes that picture's face and clothes along.
    """
    package = subject.package
    masters = {
        each.id: master
        for each in package.characters
        if (master := package.identity_master(each.id)) is not None
    }
    if not masters:
        raise Unavailable("no character names an identity master to draw its looks from")
    issues: list[Issue] = []
    for position, asset in enumerate(package.assets):
        if asset.source is not Provision.GENERATE or asset.subject_id is None:
            continue
        wearer = package.wearer(asset.subject_id)
        if wearer is None or wearer.id not in masters:
            continue
        for place, name in enumerate(asset.depends_on):
            parent = next((each for each in package.assets if each.id == name), None)
            if parent is not None and (why := _fault(wearer, asset, parent, masters[wearer.id])):
                issues.append(_issue(position, place, asset, parent, why))
    LOG.debug("%d look plates start from a picture other than the master", len(issues))
    return issues


def _fault(wearer: Character, plate: Asset, parent: Asset, master: Asset) -> str | None:
    """Why a parent of a look plate is the wrong start, or None when it is a fair one."""
    if parent.id == master.id or parent.is_garment or parent.is_frame or parent.is_face_view:
        return None
    if parent.subject_id is None:
        return None
    given = parent.source is not Provision.GENERATE
    if given and parent.subject_id in {wearer.id, *(each.id for each in wearer.looks)}:
        return "a given picture of the person that is not the master, so its clothes come along"
    if parent.subject_id != plate.subject_id and any(
        each.id == parent.subject_id for each in wearer.looks
    ):
        return "the plate of another look, so the clothes of that look come along"
    return None


def _issue(position: int, place: int, plate: Asset, parent: Asset, why: str) -> Issue:
    return Issue(
        f"assets[{position}].depends_on[{place}]",
        f"The look plate {shown(plate.id)} starts from {shown(parent.id)}, {why}, and the "
        "master is the picture that fixes this person's face.",
        f"{plate.id} depends on {parent.id} ({parent.kind})",
        FixKind.CREATIVE,
        "Draw the look from the identity master and a picture of the garment or words that name "
        "it, so that the face comes from one picture in every look.",
    )
