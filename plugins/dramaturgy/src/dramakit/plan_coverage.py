"""SHT-086 and SHT-087: a scene is seen both from far and from close, and a cut between two shots
of a scene moves the size."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from dramakit.families import Coverage
from dramakit.findings import FixKind, Issue
from dramakit.plan_shots import size_of
from dramakit.shot_list import ListedShot, in_play_order, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown, spelling_key

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Scene:
    """The main-line shots of one scene that name a size, in play order, and whether an insert
    lies over the scene.
    """

    id: str
    shots: tuple[ListedShot, ...]
    has_insert: bool


def scene_coverage(subject: Subject) -> list[Issue]:
    """SHT-086: a scene of enough sized main-line shots holds a far shot and a close one; an
    insert over the scene is a close shot.
    """
    coverage = _coverage_of(subject)
    far = _spelled(coverage.far_sizes)
    near = _spelled(coverage.near_sizes)
    issues = []
    for scene in _scenes(subject):
        if len(scene.shots) < coverage.scene_shots:
            continue
        keys = {spelling_key(_size(each)) for each in scene.shots}
        lacks_far = keys.isdisjoint(far)
        lacks_near = keys.isdisjoint(near) and not scene.has_insert
        if lacks_far or lacks_near:
            issues.append(_missing(scene, coverage, lacks_far, lacks_near))
    LOG.debug("%d scenes lack a far or a close shot", len(issues))
    return issues


def size_steps(subject: Subject) -> list[Issue]:
    """SHT-087: two main-line shots of one scene that follow each other keep their size, or move
    it by fewer steps of the size ladder than the family asks. A shot without a size is no
    neighbour, and a pair with a size off the ladder is left to the vocabulary rule.
    """
    coverage = _coverage_of(subject)
    sizes = subject.catalog.families.camera.sizes
    ladder = {spelling_key(size): place for place, size in enumerate(sizes)}
    played = main_line(subject.package)
    issues = []
    for before, after in pairwise(played):
        if before.shot.scene_id != after.shot.scene_id:
            continue
        steps = _steps_between(before, after, ladder)
        if steps is not None and steps < coverage.size_step:
            issues.append(_unmoved(before, after, steps, coverage.size_step, subject.brief.family))
    LOG.debug("%d cuts keep the size", len(issues))
    return issues


def _coverage_of(subject: Subject) -> Coverage:
    coverage = subject.params.coverage
    if coverage is None:
        raise Unavailable("the family table holds no coverage row")
    if not any(size_of(each.picture.shot) for each in main_line(subject.package)):
        raise Unavailable("no shot of the plan names a camera size")
    return coverage


def _scenes(subject: Subject) -> list[_Scene]:
    """The scenes in the order they first play; a shot of no size is no coverage."""
    played = in_play_order(subject.package)
    inserted = {each.shot.scene_id for each in played if each.shot.is_insert}
    shots: dict[str, list[ListedShot]] = {}
    for each in played:
        if not each.shot.is_insert and size_of(each.picture.shot) is not None:
            shots.setdefault(each.shot.scene_id, []).append(each)
    return [_Scene(scene, tuple(found), scene in inserted) for scene, found in shots.items()]


def _spelled(sizes: tuple[str, ...]) -> frozenset[str]:
    return frozenset(spelling_key(size) for size in sizes)


def _size(listed: ListedShot) -> str:
    size = size_of(listed.picture.shot)
    if size is None:
        raise ValueError(f"shot {listed.shot.id!r} names no size")
    return size


def _steps_between(before: ListedShot, after: ListedShot, ladder: Mapping[str, int]) -> int | None:
    places = []
    for each in (before, after):
        size = size_of(each.picture.shot)
        place = None if size is None else ladder.get(spelling_key(size))
        if place is None:
            return None
        places.append(place)
    return abs(places[0] - places[1])


def _missing(scene: _Scene, coverage: Coverage, lacks_far: bool, lacks_near: bool) -> Issue:
    far = ", ".join(map(shown, coverage.far_sizes))
    near = ", ".join(map(shown, coverage.near_sizes))
    first, last = scene.shots[0], scene.shots[-1]
    name = shown(scene.id)
    held = ", ".join(dict.fromkeys(shown(_size(each)) for each in scene.shots))
    lacking = f"no far size ({far})" if lacks_far else f"no close size ({near}) and no insert"
    if lacks_far and lacks_near:
        lacking = f"neither a far size ({far}) nor a close one ({near}) nor an insert"
    fixes = []
    if lacks_far:
        fixes.append(f"Give {shown(first.shot.id)} a far size ({far}).")
    if lacks_near:
        fixes.append(
            f"Give {shown(last.shot.id)} a close size ({near}), or cover the scene with an insert."
        )
    target = first if lacks_far else last
    return Issue(
        path=f"shots[{target.picture.position}].camera.size",
        message=f"Scene {name} holds {counted(len(scene.shots), 'shot')} and shows {lacking}.",
        quote=f"shots[].camera.size is {held} in scene {name}; from {coverage.scene_shots} shots "
        f"on a scene shows a far size ({far}) and a close one ({near}, or an insert over it)",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=" ".join(fixes),
    )


def _owner(after: ListedShot) -> str:
    """The shot whose size is to change; a window of a take has the size of its take."""
    owner = shown(after.picture.shot.id)
    if after.picture is not after:
        owner += f", which {shown(after.shot.id)} shows again,"
    return owner


def _unmoved(before: ListedShot, after: ListedShot, steps: int, least: int, family: str) -> Issue:
    pair = f"{shown(before.shot.id)} and {shown(after.shot.id)}"
    first, second = shown(_size(before)), shown(_size(after))
    scene = shown(after.shot.scene_id)
    apart = counted(steps, "step")
    if steps == 0:
        message = f"{pair} are cut together at the same size {second}."
    else:
        message = (
            f"{pair} are cut together {apart} apart ({first}, {second}); "
            f"the {family} family asks {least}."
        )
    return Issue(
        path=f"shots[{after.picture.position}].camera.size",
        message=message,
        quote=f"shots[].camera.size is {first} then {second} in scene {scene}; "
        f"a cut moves the size at least {counted(least, 'step')} of the size ladder",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give {_owner(after)} a size {counted(least, 'step')} or more from "
        f"{first}, or keep the size and record the reason for it.",
    )
