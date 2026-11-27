"""SHT-025: a tracked state such as health, integrity or condition never falls in play order,
across the film or, for a state of one scene, within its scene.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import TrackedState
from dramakit.package_terms import StateScope
from dramakit.shot_list import ListedShot, main_line
from dramakit.state_scope import scope_of
from dramakit.subject import Subject, Unavailable
from dramakit.text import folded, shown

LOG = logging.getLogger(__name__)


class _Seen(NamedTuple):
    """Where a state was last given a level, and which level it was."""

    played: ListedShot
    place: int
    tracked: TrackedState

    @property
    def level(self) -> int:
        return self.tracked.level

    @property
    def scene_id(self) -> str:
        return self.played.shot.scene_id


def state_monotonic(subject: Subject) -> list[Issue]:
    """SHT-025: each level is at least the one the same state had in the shot before, unless the
    state is one of a scene and that shot lies in another scene.
    """
    played = main_line(subject.package)
    if not any(each.shot.tracked for each in played):
        raise Unavailable("no shot of the package tracks a state, so no level can fall")
    issues: list[Issue] = []
    last: dict[tuple[str, str], _Seen] = {}
    for each in played:
        for place, tracked in enumerate(each.shot.tracked):
            key = (tracked.id, folded(tracked.state))
            now = _Seen(each, place, tracked)
            before = last.get(key)
            if before is not None and _binds(before, now) and now.level < before.level:
                issues.append(_issue(before, now))
            last[key] = now
    LOG.debug("%d falls among the levels of %d shots", len(issues), len(played))
    return issues


def _binds(before: _Seen, now: _Seen) -> bool:
    """Whether the earlier level holds the later one. The later entry's scope decides, since its
    level is the one judged; a continuous joint is SHT-024's, whatever the scope.
    """
    if scope_of(now.tracked) is StateScope.FILM or before.scene_id == now.scene_id:
        return True
    LOG.debug(
        "the %s of %s starts again in %s: a state of one scene, last seen in %s",
        shown(now.tracked.state),
        shown(now.tracked.id),
        shown(now.scene_id),
        shown(before.scene_id),
    )
    return False


def _issue(before: _Seen, now: _Seen) -> Issue:
    name = f"{shown(now.tracked.state)} of {shown(now.tracked.id)}"
    of_scene = scope_of(now.tracked) is StateScope.SCENE
    return Issue(
        path=f"{now.played.path}.tracked[{now.place}].level",
        message=f"The {name} falls from level {before.level} in "
        f"{shown(before.played.shot.id)} to level {now.level} in "
        f"{shown(now.played.shot.id)}, and a tracked state never falls"
        f"{' within its scene' if of_scene else ''}.",
        quote=f"{now.played.path}.tracked[{now.place}].level is {now.level} and "
        f"{before.played.path}.tracked[{before.place}].level is {before.level} for the "
        f"same state, which must not fall in play order{' within the scene' if of_scene else ''}",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give the {name} at least level {before.level} in "
        f"{shown(now.played.shot.id)}, or a lower level in {shown(before.played.shot.id)} if "
        "that one was set too high.",
    )
