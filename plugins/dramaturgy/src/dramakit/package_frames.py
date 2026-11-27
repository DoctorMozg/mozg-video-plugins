"""What the checks of a first frame (SHT-056) and of a last frame (SHT-062) have in common."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Asset
from dramakit.profiles import GeneratorProfile
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def generator_or_none(subject: Subject) -> GeneratorProfile | None:
    """The generator profile of the brief, or None when the brief names none the catalog has."""
    try:
        return subject.generator
    except Unavailable as unknown:
        LOG.debug("the request fields are not told: %s", unknown)
        return None


def frame_with_subject(place: int, asset: Asset, kind: str) -> Issue:
    """A frame asset of this kind that names a subject: the checks of plates count a subject's
    assets as its plates, and a frame is a picture of a moment, not a plate of the subject.
    """
    named = asset.subject_id
    if named is None:
        raise ValueError(f"the asset {asset.id!r} names no subject, so it has no fault to report")
    path = f"assets[{place}].subject_id"
    return Issue(
        path,
        f"The {kind} {shown(asset.id)} names the subject {shown(named)}, so the checks of "
        "plates would count the frame as a plate of it.",
        f"{path} is {shown(named)} on an asset of kind '{kind}'",
        FixKind.MECHANICAL,
        "Take subject_id out of the frame asset and name the plates it is drawn from in "
        "depends_on.",
    )
