"""SHT-045: a generated shot that continues another continues from a shot its engine made."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package_terms import Engine, Origin, Transition
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The check that makes the generation plan, which refuses the same shot as an error.
PLAN_CHECK = "package.exports"


class _Continuation(NamedTuple):
    """A continuous generated shot and the shot that it names as its source."""

    later: ListedShot
    source: ListedShot

    @property
    def path(self) -> str:
        return f"{self.later.path}.continuity_from"

    @property
    def refused_by_plan(self) -> bool:
        """The plan asks fal for the later shot and finds no fal clip to take the end of."""
        return self.later.shot.on_fal

    @property
    def source_kind(self) -> str:
        """What made the source: its origin, or for a generated shot its engine."""
        source = self.source.shot
        return source.engine.value if source.origin is Origin.GENERATED else source.origin.value


def continuation_source(subject: Subject) -> list[Issue]:
    """SHT-045: a continuous shot starts from the end of a clip its own engine made. A footage
    shot, a still and a title have no such clip; fal cannot start from an animated take, and
    animkit, which renders from a scene, cannot start from a fal clip.
    """
    package = subject.package
    found = _without_own_source(listed_shots(package))
    if not found:
        raise Unavailable("no generated shot continues a shot that its engine did not make")
    if subject.runs(PLAN_CHECK):
        found = [each for each in found if not each.refused_by_plan]
        if not found:
            raise Unavailable(
                "the generation plan is made in this run, and PKG-006 refuses the same shot there"
            )
    LOG.debug(
        "%s: %d generated shots continue a shot that their engine did not make",
        package.package_id,
        len(found),
    )
    return [_issue(each) for each in found]


def _without_own_source(listed: Sequence[ListedShot]) -> list[_Continuation]:
    first: dict[str, ListedShot] = {}
    for each in listed:
        first.setdefault(each.shot.id, each)
    return [
        _Continuation(later, source)
        for later in listed
        if later.shot.origin is Origin.GENERATED
        and later.shot.transition is Transition.CONTINUOUS
        and later.shot.continuity_from is not None
        and (source := first.get(later.shot.continuity_from)) is not None
        and (source.shot.origin is not Origin.GENERATED or source.shot.engine != later.shot.engine)
    ]


def _issue(found: _Continuation) -> Issue:
    if found.later.shot.engine is Engine.ANIMATED:
        return _animated_issue(found)
    later, source, kind = found.later.shot, found.source.shot, found.source_kind
    field = "engine" if source.origin is Origin.GENERATED else "origin"
    return Issue(
        found.path,
        f"The generated shot {shown(later.id)} continues from the {kind} shot {shown(source.id)}, "
        f"which has no {'fal' if field == 'engine' else 'generated'} clip to take the end of.",
        f"{found.path} is {shown(source.id)} and {found.source.path}.{field} is {kind}; a "
        "continuous shot starts from the end of the generated clip that it continues",
        FixKind.CREATIVE,
        f"Change the transition of {shown(later.id)} to a cut, or continue it from a "
        f"{'fal' if field == 'engine' else 'generated'} shot.",
    )


def _animated_issue(found: _Continuation) -> Issue:
    later, source, kind = found.later.shot, found.source.shot, found.source_kind
    field = "engine" if source.origin is Origin.GENERATED else "origin"
    return Issue(
        found.path,
        f"The animated shot {shown(later.id)} continues from the {kind} shot {shown(source.id)}, "
        "but animkit renders it from a scene and cannot start from the end of that clip.",
        f"{found.path} is {shown(source.id)} and {found.source.path}.{field} is {kind}; an "
        "animated shot continues only an animated shot, whose scene can end where it starts",
        FixKind.CREATIVE,
        f"Change the transition of {shown(later.id)} to a cut, or continue it from an animated "
        "shot.",
    )
