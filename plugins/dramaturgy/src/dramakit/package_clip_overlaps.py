"""SHT-044: two footage shots do not cut the same moment of one clip."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from dramakit.errors import PackageError
from dramakit.findings import FixKind, Issue
from dramakit.footage_coverage import Coverage, Fault, FaultKind, Stretch, cover
from dramakit.package import Shot
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def clip_overlaps(subject: Subject) -> list[Issue]:
    """SHT-044: each stretch that starts inside an earlier one of the same clip, as `dramakit
    footage coverage` tells it; stretches that only touch are no overlap.
    """
    package = subject.package
    try:
        covered = cover(package, package.package_id)
    except PackageError as error:
        raise Unavailable(str(error)) from error
    if all(len(use.stretches) < 2 for use in covered.clips):
        raise Unavailable("no clip is cut by two footage shots, so no stretch can overlap another")
    places = _places(package.shots)
    stretches = _by_shot(covered)
    issues = [
        _issue(fault, places, stretches)
        for fault in covered.faults
        if fault.kind is FaultKind.OVERLAP
    ]
    LOG.debug("%s: %d stretches of a clip that overlap another", package.package_id, len(issues))
    return issues


def _places(shots: Sequence[Shot]) -> Mapping[str, int]:
    found: dict[str, int] = {}
    for place, shot in enumerate(shots):
        found.setdefault(shot.id, place)
    return found


def _by_shot(covered: Coverage) -> Mapping[str, Stretch]:
    found: dict[str, Stretch] = {}
    for use in covered.clips:
        for stretch in use.stretches:
            found.setdefault(stretch.shot_id, stretch)
    return found


def _issue(fault: Fault, places: Mapping[str, int], stretches: Mapping[str, Stretch]) -> Issue:
    reaching, later = (stretches[shot_id] for shot_id in fault.shots)
    earlier_at, later_at = (f"shots[{places[each.shot_id]}]" for each in (reaching, later))
    return Issue(
        f"{later_at}.in_s",
        f"The {fault.message}.",
        f"{earlier_at} cuts {reaching.in_s:g} to {reaching.out_s:g} s of {shown(reaching.clip_id)} "
        f"and {later_at} cuts {later.in_s:g} to {later.out_s:g} s of it; the two stretches share "
        "a moment",
        FixKind.CREATIVE,
        f"Cut shot {shown(later.shot_id)} from another part of the clip, or keep the repeat if "
        "the same moment is meant to be seen twice.",
    )
