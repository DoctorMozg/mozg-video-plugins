"""SHT-061: the shots in which a face performs are not all framed the same way."""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import NamedTuple

from dramakit.allowance import Allowance, allow_issue
from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.package_terms import Origin
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown, spelling_key

LOG = logging.getLogger(__name__)

# Two shots look alike by chance; a performance of three or more can be told to lack variety.
MIN_SHOTS = 3

# How each staged character faces and turns, as the words of the contract.
Staged = tuple[tuple[str, str], ...]


class _Framed(NamedTuple):
    """A shot that tells its size and its staging."""

    listed: ListedShot
    size: str
    staged: Staged

    @property
    def framing(self) -> tuple[str, Staged]:
        """What makes two shots alike: the size whatever its spelling, and the staging."""
        return spelling_key(self.size), self.staged


def performance_variety(subject: Subject) -> list[Issue]:
    """SHT-061: more than half of the performance shots do not share one size, facing and turn,
    and they do not all share one camera angle.
    """
    shots = [
        each
        for each in listed_shots(subject.package, Origin.GENERATED)
        if each.shot.makes_request and each.shot.is_performance
    ]
    if len(shots) < MIN_SHOTS:
        raise Unavailable(f"fewer than {MIN_SHOTS} generated shots are song-synced or lip-synced")
    allowances = subject.package.brief.allowances
    issues = [*_framed_alike(shots, allowances), *_one_angle(shots, allowances)]
    LOG.debug("%d performance shots, %d findings", len(shots), len(issues))
    return issues


def _framed(listed: ListedShot) -> _Framed | None:
    shot = listed.shot
    if shot.camera is None or not shot.camera.size or shot.staging is None:
        return None
    staged = tuple(
        (each.facing.value, each.turned.value)
        for each in shot.staging.subjects
        if each.face is None
    )
    return _Framed(listed, shot.camera.size, staged)


def _framed_alike(shots: list[ListedShot], allowances: tuple[Allowance, ...]) -> list[Issue]:
    groups: defaultdict[tuple[str, Staged], list[_Framed]] = defaultdict(list)
    for each in shots:
        framed = _framed(each)
        if framed is not None:
            groups[framed.framing].append(framed)
    if not groups:
        return []
    alike = max(groups.values(), key=len)
    if len(alike) * 2 <= len(shots):
        return []
    first = alike[0]
    path = f"{first.listed.path}.camera.size"
    issue = Issue(
        path,
        f"{len(alike)} of the {len(shots)} shots in which a face performs "
        f"({_ids([each.listed for each in alike])}) share the size {shown(first.size)} and "
        f"the same facing and turn ({_staged(first.staged)}).",
        f"{path} is {shown(first.size)}; the staging of the {len(alike)} shots reads alike",
        FixKind.CREATIVE,
        "Vary the size, or the facing and turn, of some of these shots, or keep them with a "
        "reason if the sameness is the point.",
    )
    ids = [each.listed.shot.id for each in alike]
    return [allow_issue(issue, "SHT-061", allowances, ids, first.size)]


def _angle_of(shot: Shot) -> str | None:
    camera = shot.camera
    return camera.angle if camera is not None and camera.angle else None


def _one_angle(shots: list[ListedShot], allowances: tuple[Allowance, ...]) -> list[Issue]:
    angle = _angle_of(shots[0].shot)
    if angle is None:
        return []
    for each in shots:
        other = _angle_of(each.shot)
        if other is None or spelling_key(other) != spelling_key(angle):
            return []
    path = f"{shots[0].path}.camera.angle"
    issue = Issue(
        path,
        f"All {len(shots)} shots in which a face performs ({_ids(shots)}) are shot from "
        f"one camera angle, {shown(angle)}.",
        f"{path} is {shown(angle)}, and so is the angle of every other performance shot",
        FixKind.CREATIVE,
        "Shoot some of these shots from another angle, or keep them with a reason if the "
        "single angle is the point.",
    )
    ids = [each.shot.id for each in shots]
    return [allow_issue(issue, "SHT-061", allowances, ids, angle)]


def _ids(shots: list[ListedShot]) -> str:
    return ", ".join(shown(each.shot.id) for each in shots)


def _staged(staged: Staged) -> str:
    if not staged:
        return "no one staged"
    return "; ".join(f"facing {facing}, {turn}" for facing, turn in staged)
