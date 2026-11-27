"""PKG-005: the profile revisions the provenance records are the ones the brief names."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

# The members of the brief that name a profile, and the key the provenance records each under.
_PROFILES = (
    ("structure_template", "structure template"),
    ("generator_profile", "generator profile"),
    ("voice_profile", "voice profile"),
    ("image_profile", "image profile"),
    ("music_profile", "music profile"),
)


def profile_revisions(subject: Subject) -> list[Issue]:
    recorded = subject.package.tail.provenance.profile_revs
    if not recorded:
        raise Unavailable("the provenance records no profile revisions to compare with the brief")
    kept = [(key, label, recorded[key]) for key, label in _PROFILES if key in recorded]
    if not kept:
        raise Unavailable("the provenance records no revision of a profile the brief can name")
    issues = []
    for key, label, revision in kept:
        named = getattr(subject.brief, key)
        if revision != named:
            issues.append(_differs(key, label, revision, named))
    LOG.debug(
        "%s: %d profile records differ from the brief", subject.package.package_id, len(issues)
    )
    return issues


def _differs(key: str, label: str, kept: str, named: str | None) -> Issue:
    path = f"tail.provenance.profile_revs.{key}"
    said = f"names {named}" if named is not None else f"names no {label}"
    return Issue(
        path,
        f"The provenance records the {label} {kept}, but the brief {said}.",
        f"{path} is {kept}; brief.{key} is {named if named is not None else 'not set'}, and the "
        "two name the revision in use",
        FixKind.CREATIVE,
        f"Build the package again with the {label} the brief names, or name {kept} in the brief.",
    )
