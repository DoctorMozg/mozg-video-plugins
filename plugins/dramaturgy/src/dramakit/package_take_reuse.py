"""SHT-052: a shot that shows a window of another shot's take names a shot that makes one, and
describes no picture of its own.
"""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package, Shot
from dramakit.package_terms import Origin
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

# The picture of a reuse is the picture of its owner, so what describes one is the owner's alone.
PICTURE_MEMBERS = (
    "camera",
    "action",
    "staging",
    "start_state",
    "end_state",
    "causal_beats",
    "characters",
    "looks",
    "props",
    "speech_ref",
    "continuity_from",
)


def take_reuse(subject: Subject) -> list[Issue]:
    """SHT-052: take_from names a generated shot that makes its own request, and a shot that
    names one carries none of the members that describe a picture.
    """
    package = subject.package
    reusing = [listed for listed in listed_shots(package) if listed.shot.is_reuse]
    if not reusing:
        raise Unavailable("no shot of the package takes its take from another shot")
    issues: list[Issue] = []
    for listed in reusing:
        issues.extend(_faults(package, listed))
    LOG.debug("%s: %d faults in %d reuses", package.package_id, len(issues), len(reusing))
    return issues


def _faults(package: Package, listed: ListedShot) -> list[Issue]:
    shot = listed.shot
    issues: list[Issue] = []
    fault = package.takes.fault_of(shot)
    if fault is not None:
        issues.append(_no_take(package, listed, fault))
    carried = tuple(member for member in PICTURE_MEMBERS if _carries(shot, member))
    if carried:
        issues.append(_described_twice(listed, carried))
    return issues


def _carries(shot: Shot, member: str) -> bool:
    value = getattr(shot, member)
    return bool(value) if isinstance(value, tuple) else value is not None


def _no_take(package: Package, listed: ListedShot, fault: str) -> Issue:
    shot = listed.shot
    path = f"{listed.path}.take_from"
    return Issue(
        path,
        f"Shot {shot.id} {fault}.",
        f"{path} is {shot.take_from}; a shot shows a window of the take of a generated shot that "
        "makes its own request",
        FixKind.CREATIVE,
        _fix(package, shot),
    )


def _fix(package: Package, shot: Shot) -> str:
    name = shot.take_from
    target = None if name is None or name == shot.id else package.shot(name)
    if shot.origin is not Origin.GENERATED:
        return "Take take_from out of the shot, since only a generated shot shows a take."
    if target is not None and target.origin is Origin.GENERATED and target.take_from is not None:
        return f"Set take_from to {target.take_from}, the shot whose request makes the take."
    return (
        "Name a generated shot that makes its own request in take_from, or take take_from and "
        "the window out of the shot."
    )


def _described_twice(listed: ListedShot, carried: tuple[str, ...]) -> Issue:
    shot = listed.shot
    members = and_list(carried)
    return Issue(
        listed.path,
        f"Shot {shot.id} shows a window of the take of {shot.take_from} and also holds {members}, "
        "which describe a picture the take already has.",
        f"{listed.path}.take_from is {shot.take_from} and {listed.path} holds {members}; a shot "
        "that shows a window of another take carries none of them",
        FixKind.CREATIVE,
        f"Take {members} out of the shot; {shot.take_from} describes the picture. To describe "
        "another picture, drop take_from and let the shot make its own request.",
    )
