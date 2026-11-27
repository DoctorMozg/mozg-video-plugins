"""SHT-073: a key shot stands out of the cut, in a size neither neighbour has and as the longest
hold of its scene."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence

from dramakit.budget_common import num
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.plan_shots import size_of
from dramakit.shot_list import ListedShot, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def key_shots(subject: Subject) -> list[Issue]:
    """SHT-073: each key shot differs in size from the shots on both sides of it and holds longer
    than every other shot of its scene, lengths within one frame counting as one.
    """
    played = main_line(subject.package)
    marked = [(place, listed) for place, listed in enumerate(played) if listed.shot.key]
    if not marked:
        raise Unavailable("no shot of the plan is marked as a key shot in shots[].key")
    frame = frame_s(subject)
    issues = [
        issue
        for place, listed in marked
        for issue in (*_same_size(played, place), *_outheld(played, listed, frame))
    ]
    LOG.debug(
        "%s: %d findings on %d key shots", subject.package.package_id, len(issues), len(marked)
    )
    return issues


def _same_size(played: Sequence[ListedShot], place: int) -> Iterator[Issue]:
    key = played[place]
    size = size_of(key.picture.shot)
    if size is None:
        LOG.debug("key shot %s names no size, so its neighbours are not compared", key.shot.id)
        return
    sides = (
        played[place - 1] if place else None,
        played[place + 1] if place + 1 < len(played) else None,
    )
    alike = [side for side in sides if side is not None and size_of(side.picture.shot) == size]
    if not alike:
        return
    names = and_list([shown(side.shot.id) for side in alike])
    yield Issue(
        path=f"{key.path}.camera.size",
        message=f"Key shot {shown(key.shot.id)} ({key.shot.key}) is {shown(size)}, as {names} "
        "beside it, so the cut does not set it apart.",
        quote=f"shots[].camera.size of {shown(key.shot.id)} is {shown(size)}, the same as {names} "
        "next to it in play order; a key shot differs in size from both neighbours",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Give {shown(key.shot.id)} a size that neither neighbour has, or change "
        f"the size of {names}.",
    )


def _outheld(played: Sequence[ListedShot], key: ListedShot, frame: float) -> Iterator[Issue]:
    shot = key.shot
    rivals = [
        other
        for other in played
        if other.shot.scene_id == shot.scene_id
        and other is not key
        and other.shot.planned_s > shot.planned_s - frame - EPSILON
    ]
    if not rivals:
        return
    longest = max(rivals, key=lambda other: other.shot.planned_s)
    scene = shown(shot.scene_id)
    yield Issue(
        path=f"{key.path}.planned_s",
        message=f"Key shot {shown(shot.id)} ({key.shot.key}) lasts {num(shot.planned_s)} s, and "
        f"{shown(longest.shot.id)} of scene {scene} lasts {num(longest.shot.planned_s)} s, so it "
        "is not the longest hold of its scene.",
        quote=f"shots[].planned_s of {shown(shot.id)} is {num(shot.planned_s)} and of "
        f"{shown(longest.shot.id)} in scene {scene} is {num(longest.shot.planned_s)}; a key shot "
        f"holds longest in its scene, by more than one frame ({frame:.4g} s)",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Lengthen {shown(shot.id)}, or shorten {shown(longest.shot.id)}, so the "
        "key shot holds longest.",
    )
