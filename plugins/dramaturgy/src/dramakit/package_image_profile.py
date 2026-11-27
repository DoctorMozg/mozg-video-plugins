"""CHR-021: a package with an asset to generate names an image profile that the plugin ships."""

from __future__ import annotations

import logging

from dramakit.findings import Issue
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted
from dramakit.vocab_profiles import Need, unset, unusable

LOG = logging.getLogger(__name__)

_FIELD = "image_profile"


def image_profile(subject: Subject) -> list[Issue]:
    """CHR-021: the plates cannot be drawn unless the brief names an image profile that exists."""
    wanted = sum(1 for asset in subject.package.assets if asset.source is Provision.GENERATE)
    if not wanted:
        raise Unavailable("no asset of the package is to be generated")
    try:
        _ = subject.image
    except Unavailable as error:
        LOG.debug("%s: the image profile is unusable: %s", subject.package.package_id, error)
        shipped = [profile.ref for profile in subject.catalog.profiles.images]
        named = subject.brief.image_profile
        if named is not None:
            return [unusable(_FIELD, shipped, named, str(error))]
        need = Need(
            "image profile",
            "a package with assets to generate",
            f"assets[] holds {counted(wanted, 'asset')} with source generate",
        )
        return [unset(_FIELD, shipped, need)]
    return []
