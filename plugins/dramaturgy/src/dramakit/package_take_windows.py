"""SHT-051: the window of a shot lies inside its take and is as long as the shot plays."""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package_takes import Take
from dramakit.package_terms import Origin
from dramakit.shot_list import ListedShot, listed_shots, paths_by_id
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def take_windows(subject: Subject) -> list[Issue]:
    """SHT-051: a window starts at 0 or later, ends after it starts and by the end of its take,
    and is as long as the shot plays, give or take a frame. A shot with no take to show is left
    to SHT-052.
    """
    package = subject.package
    shots = listed_shots(package, Origin.GENERATED)
    if not shots:
        raise Unavailable("no shot of the package is generated")
    frame = frame_s(subject)
    places = paths_by_id(package)
    issues: list[Issue] = []
    for listed in shots:
        if package.takes.fault_of(listed.shot) is None:
            issues.extend(window_faults(listed, package.takes.of(listed.shot), places, frame))
    LOG.debug("%s: %d faults in the windows of takes", package.package_id, len(issues))
    return issues


def window_faults(
    listed: ListedShot, take: Take, places: dict[str, str], frame: float
) -> list[Issue]:
    """The first fault of the window of a shot that has a take to show, as a list of one or none.
    `places` is the path of each shot by id, and `frame` the slack allowed in a length.
    """
    shot, path = listed.shot, listed.path
    if shot.in_s is not None and shot.in_s < -EPSILON:
        return [_before_the_take(listed, take)]
    if take.out_s <= take.in_s + EPSILON:
        return [_not_after_start(listed, take)]
    if take.out_s > take.length_s + EPSILON:
        return [_past_the_take(listed, take, places)]
    window = take.out_s - take.in_s
    if shot.out_s is not None and abs(window - shot.planned_s) > frame + EPSILON:
        return [_not_the_length_played(listed, take, frame)]
    LOG.debug("shot %s at %s: its window holds", shot.id, path)
    return []


def _before_the_take(listed: ListedShot, take: Take) -> Issue:
    path = f"{listed.path}.in_s"
    return Issue(
        path,
        f"The window of shot {take.shot.id} starts at {seconds(take.in_s)}, before the start of "
        "its take.",
        f"{path} is {num(take.in_s)}, and a window starts at 0 or later",
        FixKind.CREATIVE,
        "Start the window at 0 s or later.",
    )


def _not_after_start(listed: ListedShot, take: Take) -> Issue:
    path = f"{listed.path}.out_s"
    return Issue(
        path,
        f"The window of shot {take.shot.id} ends at {seconds(take.out_s)}, which is not after "
        f"its start at {seconds(take.in_s)}.",
        f"{path} is {num(take.out_s)}, and {listed.path}.in_s is {num(take.in_s)}",
        FixKind.CREATIVE,
        "End the window after it starts.",
    )


def _past_the_take(listed: ListedShot, take: Take, places: dict[str, str]) -> Issue:
    shot, owner = take.shot, take.owner
    field = "out_s" if shot.out_s is not None else "planned_s"
    asked = "take_s" if owner.take_s is not None else "planned_s"
    path = f"{listed.path}.{field}"
    whose = "its take" if owner is shot else f"the take of {owner.id}"
    return Issue(
        path,
        f"The window of shot {shot.id} ends at {seconds(take.out_s)}, but {whose} is "
        f"{seconds(take.length_s)} long.",
        f"{path} puts the end of the window at {num(take.out_s)}; {places[owner.id]}.{asked} "
        f"gives the take {num(take.length_s)} s",
        FixKind.CREATIVE,
        f"End the window by {seconds(take.length_s)}, or ask a longer take with take_s on "
        f"{owner.id}.",
    )


def _not_the_length_played(listed: ListedShot, take: Take, frame: float) -> Issue:
    shot = take.shot
    window = take.out_s - take.in_s
    path = f"{listed.path}.planned_s"
    return Issue(
        path,
        f"Shot {shot.id} plays for {seconds(shot.planned_s)}, but its window from "
        f"{seconds(take.in_s)} to {seconds(take.out_s)} runs {seconds(window)}.",
        f"{path} is {num(shot.planned_s)}; out_s less in_s is {num(window)}, and the two may "
        f"differ by one frame, {num(round(frame, 4))} s",
        FixKind.CREATIVE,
        f"Set planned_s to {num(window)}, or move the end of the window to "
        f"{num(take.in_s + shot.planned_s)} s.",
    )
