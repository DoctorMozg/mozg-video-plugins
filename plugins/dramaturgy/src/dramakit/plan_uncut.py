"""TIM-020: no stretch of picture plays longer than the family's uncut limit without a cut."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from itertools import pairwise

from dramakit.budget_common import num
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_terms import Transition
from dramakit.shot_list import ListedShot, listed_shots, paths_by_id
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Stretch:
    """Picture that plays from `start_s` to `end_s` of the piece with no cut inside it, and the
    shots that play there: one insert, or the main-line shots in play order.
    """

    start_s: float
    end_s: float
    shots: tuple[Shot, ...]

    @property
    def length_s(self) -> float:
        return self.end_s - self.start_s


def uncut_stretch(subject: Subject) -> list[Issue]:
    """TIM-020: a change of main-line shot ends a stretch unless the later shot continues the
    earlier, and the start and the end of an insert end one too; a stretch longer than the
    family's `max_uncut_s` is flagged at its first shot.
    """
    limit = subject.params.max_uncut_s
    if limit is None:
        raise Unavailable("the family table holds no uncut limit")
    package = subject.package
    if not package.timeline.main_line:
        raise Unavailable("the package holds no shot on the main line")
    paths = paths_by_id(package)
    issues = [
        _too_long(stretch, limit, paths[stretch.shots[0].id])
        for stretch in _stretches(package)
        if stretch.length_s > limit + EPSILON
    ]
    LOG.debug("%s: %d stretches over %g s", package.package_id, len(issues), limit)
    return issues


def _stretches(package: Package) -> list[_Stretch]:
    timeline = package.timeline
    inserts = [
        (timeline.start_of(each.shot), min(timeline.end_of(each.shot), timeline.runtime_s), each)
        for each in listed_shots(package)
        if each.shot.is_insert and timeline.placement_fault(each.shot) is None
    ]
    inserts = [placed for placed in inserts if placed[0] < timeline.runtime_s - EPSILON]
    cuts = {0.0, timeline.runtime_s}
    for start, end, _ in inserts:
        cuts.update((start, end))
    for _, later in pairwise(timeline.main_line):
        at = timeline.start_of(later)
        hidden = any(start < at < end for start, end, _ in inserts)
        if later.transition is not Transition.CONTINUOUS and not hidden:
            cuts.add(at)
    ordered = sorted(cuts)
    return [
        _Stretch(start, end, _playing(package, inserts, start, end))
        for start, end in pairwise(ordered)
    ]


def _playing(
    package: Package, inserts: list[tuple[float, float, ListedShot]], start: float, end: float
) -> tuple[Shot, ...]:
    """The insert on top of the span if one covers it, else the main-line shots under it."""
    over = [
        each.shot
        for first, last, each in inserts
        if first <= start + EPSILON and end <= last + EPSILON
    ]
    if over:
        return (max(over, key=lambda shot: shot.order),)
    return package.timeline.under(start, end)


def _too_long(stretch: _Stretch, limit: float, path: str) -> Issue:
    first, last = stretch.shots[0], stretch.shots[-1]
    length = num(stretch.length_s)
    place = f"{first.id} at {num(stretch.start_s)} s to {last.id} at {num(stretch.end_s)} s"
    if first.is_insert:
        fix = f"Cut {first.id} to {num(limit)} s or less, or split it into two inserts."
    else:
        fix = f"Add an insert over {first.id} to break the stretch, or split {first.id} into two "
        fix += "shots of different sizes cut together."
        joined = [shot.id for shot in stretch.shots[1:]]
        if joined:
            fix += f" Or set the transition of {joined[0]} to a cut."
    return Issue(
        path=f"{path}.planned_s",
        message=f"From {place} the picture plays {length} s with no cut, over the "
        f"{num(limit)} s a stretch may last.",
        quote=f"shots[].planned_s and shots[].transition put {length} s between two cuts, from "
        f"{num(stretch.start_s)} s to {num(stretch.end_s)} s of the piece; the limit of the family "
        f"table is {num(limit)} s",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=fix,
    )
