"""SHT-068: a first frame shows the pose the move of its take starts from, not the move made."""

from __future__ import annotations

import logging

from dramakit.family_terms import ActionWords, PrePose, phrases_said
from dramakit.findings import FixKind, Issue
from dramakit.package import Asset, Shot
from dramakit.package_terms import Turn
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown, spelling_key

LOG = logging.getLogger(__name__)

# Words of a start pose that hold no pose of their own, so "back to camera" names "back to the
# camera". The list is ours and UNTESTED.
_LINKS = frozenset({"a", "an", "the", "to", "at", "in", "on", "of", "her", "his", "their"})


def pre_poses_in(action: str | None, actions: ActionWords) -> list[PrePose]:
    """The pre-poses of the table whose verb the action holds as whole words, in table order."""
    said = set(phrases_said([pose.verb for pose in actions.pre_poses], action))
    return [pose for pose in actions.pre_poses if pose.verb in said]


def start_turns(action: str | None, actions: ActionWords | None) -> frozenset[Turn]:
    """The turns of the face the action starts its verbs from, as turning around starts from the
    back; a frame that stages one of them shows the start pose of the table.
    """
    if actions is None:
        return frozenset()
    return frozenset(pose.turn for pose in pre_poses_in(action, actions) if pose.turn is not None)


def _names(start: str, text: str | None) -> bool:
    if text is None:
        return False
    said = set(spelling_key(text).split())
    return all(word in said for word in spelling_key(start).split() if word not in _LINKS)


def _shows_start(shot: Shot, frame: Asset, pose: PrePose) -> bool:
    if _names(pose.start, frame.brief) or _names(pose.start, shot.start_state):
        return True
    staged = () if shot.staging is None else shot.staging.subjects
    return pose.turn is not None and any(each.turned is pose.turn for each in staged)


def pre_pose(subject: Subject) -> list[Issue]:
    """SHT-068: a take plays the move its frame leaves undone, so the frame holds the start pose.
    Only the words of the table are read, and a start pose said in other words is missed (UNTESTED).
    """
    actions = subject.catalog.families.actions
    if actions is None:
        raise Unavailable("the family table lists no action words")
    package = subject.package
    frames = {asset.id: asset for asset in package.assets if asset.is_first_frame}
    opening = [
        (listed, frame)
        for listed in generated_shots(package)
        if (frame := frames.get(listed.shot.first_frame or "")) is not None
    ]
    if not opening:
        raise Unavailable("no generated shot opens on a first frame")
    issues = [
        _issue(listed, frame, pose)
        for listed, frame in opening
        for pose in pre_poses_in(listed.shot.action, actions)
        if not _shows_start(listed.shot, frame, pose)
    ]
    LOG.debug("%d first frames leave out the start pose of their move", len(issues))
    return issues


def _issue(listed: ListedShot, frame: Asset, pose: PrePose) -> Issue:
    path = f"{listed.path}.first_frame"
    verb, start, frame_id = shown(pose.verb), shown(pose.start), shown(frame.id)
    turned = "" if pose.turn is None else f", or stage the one who moves turned {pose.turn.value}"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} opens on the first frame {frame_id} and its action "
        f"{verb} starts {start}, but neither the frame nor the start state names that pose, so "
        "the frame may hold the move already made and leave the take nothing to play.",
        f"{listed.path}.action holds {verb}; neither the brief of {frame_id} nor "
        f"{listed.path}.start_state names {start}",
        FixKind.CREATIVE,
        f"Write the pose the move starts from into the brief of the frame, such as {start} "
        f"before {verb}{turned}, and leave the moment of the move to plates and inserts; keep the "
        "frame with a reason when it says that pose in other words.",
    )
