"""SHT-054: an insert is anchored to a shot of the main line, ends inside the piece, joins by a
cut, continues from nothing, is continued by nothing, and has a line of its own only if heard.
"""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_terms import InsertSound, Transition
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def insert_form(subject: Subject) -> list[Issue]:
    """SHT-054: each insert names a shot of the main line, ends by the end of the piece, joins
    by a cut and continues from no shot, no shot continues from it, and an insert that is not
    heard says nothing.
    """
    package = subject.package
    every = listed_shots(package)
    inserts = [each for each in every if each.shot.is_insert]
    if not inserts:
        raise Unavailable("no shot of the package is an insert")
    frame = frame_s(subject)
    issues: list[Issue] = []
    for listed in inserts:
        issues.extend(_unanchored(package, listed))
        issues.extend(_past_the_piece(package, listed, frame))
        issues.extend(_not_a_cut(listed))
        issues.extend(_continues(listed))
        issues.extend(_unheard_line(package, listed))
    issues.extend(_continued_from_an_insert(every))
    LOG.debug("%s: %d faults in %d inserts", package.package_id, len(issues), len(inserts))
    return issues


def _unanchored(package: Package, listed: ListedShot) -> list[Issue]:
    fault = package.timeline.placement_fault(listed.shot)
    if fault is None:
        return []
    path = f"{listed.path}.insert_over"
    return [
        Issue(
            path,
            f"Shot {listed.shot.id} {fault}.",
            f"{path} is {listed.shot.insert_over}; an insert covers a shot that is on the main "
            "line, one that is not itself an insert",
            FixKind.CREATIVE,
            "Name a shot that is not an insert in insert_over, or take insert_over and at_s out "
            "of the shot to make it a shot of the main line.",
        )
    ]


def _past_the_piece(package: Package, listed: ListedShot, frame: float) -> list[Issue]:
    shot = listed.shot
    if package.timeline.placement_fault(shot) is not None:
        return []
    if package.timeline.overrun_s(shot) <= frame + EPSILON:
        return []
    start = package.timeline.start_of(shot)
    end = start + shot.planned_s
    runtime = package.timeline.runtime_s
    path = f"{listed.path}.at_s"
    return [
        Issue(
            path,
            f"Shot {shot.id} would end at {seconds(end)}, after the piece ends at "
            f"{seconds(runtime)}.",
            f"{path} is {num(shot.at_s or 0)}; the insert starts at {num(start)} s and "
            f"{listed.path}.planned_s makes it {num(shot.planned_s)} s long, and the shots that "
            f"are not inserts play {num(runtime)} s",
            FixKind.CREATIVE,
            _earlier_start(package, shot, runtime),
        )
    ]


def _earlier_start(package: Package, shot: Shot, runtime: float) -> str:
    anchor_start = package.timeline.start_of(shot) - (shot.at_s or 0)
    latest = runtime - shot.planned_s - anchor_start
    if latest < -EPSILON:
        return f"Shorten the insert to {seconds(runtime - anchor_start)} or less."
    return (
        f"Start the insert {seconds(max(latest, 0))} or less after the start of "
        f"{shot.insert_over}, or shorten it."
    )


def _not_a_cut(listed: ListedShot) -> list[Issue]:
    if listed.shot.transition is not Transition.CONTINUOUS:
        return []
    path = f"{listed.path}.transition"
    return [
        Issue(
            path,
            f"Shot {listed.shot.id} is an insert and is set to continue the shot before it; an "
            "insert joins by a cut.",
            f"{path} is 'continuous' and {listed.path}.insert_over is {listed.shot.insert_over}",
            FixKind.MECHANICAL,
            "Set transition to 'cut', or take it out of the shot.",
        )
    ]


def _continues(listed: ListedShot) -> list[Issue]:
    source = listed.shot.continuity_from
    if source is None:
        return []
    path = f"{listed.path}.continuity_from"
    return [
        Issue(
            path,
            f"Shot {listed.shot.id} is an insert and continues from {source}; an insert "
            "continues from no shot.",
            f"{path} is {source} and {listed.path}.insert_over is {listed.shot.insert_over}",
            FixKind.CREATIVE,
            "Take continuity_from out of the shot, or take insert_over and at_s out to make it "
            "a shot of the main line.",
        )
    ]


def _continued_from_an_insert(every: list[ListedShot]) -> list[Issue]:
    inserts = {each.shot.id for each in every if each.shot.is_insert}
    return [
        _continues_an_insert(each)
        for each in every
        if not each.shot.is_insert and each.shot.continuity_from in inserts
    ]


def _continues_an_insert(listed: ListedShot) -> Issue:
    shot = listed.shot
    path = f"{listed.path}.continuity_from"
    return Issue(
        path,
        f"Shot {shot.id} continues from {shot.continuity_from}, which is an insert; no shot "
        "continues from an insert.",
        f"{path} is {shot.continuity_from}, a shot that has insert_over set",
        FixKind.CREATIVE,
        "Continue from a shot of the main line, or make the insert a shot of the main line.",
    )


def _unheard_line(package: Package, listed: ListedShot) -> list[Issue]:
    shot = listed.shot
    if shot.base_sync:
        why = "follows the line its anchor plays and has none of its own"
        fix = (
            "Give the line to a shot of the main line; the insert follows the sound of its anchor."
        )
    elif shot.insert_sound is InsertSound.UNDER:
        why = "is silent while the sound under it plays, so nobody would hear its line"
        fix = (
            "Give the line to a shot of the main line, or set insert_sound to 'add' or 'own' so "
            "that the insert is heard."
        )
    else:
        return []
    cause = f"insert_sound is {shot.insert_sound.value}" + (
        "; base_sync is true" if shot.base_sync else ""
    )
    found = [(f"{listed.path}.speech_ref", shot.speech_ref)] if shot.speech_ref is not None else []
    found += [
        (f"narration[{position}].shot_id", line.shot_id)
        for position, line in enumerate(package.narration)
        if line.shot_id == shot.id
    ]
    return [
        Issue(
            path,
            f"Shot {shot.id} is an insert that {why}.",
            f"{path} is {shown(value)}; {cause}",
            FixKind.CREATIVE,
            fix,
        )
        for path, value in found
    ]
