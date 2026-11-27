"""SHT-081: shots of one place in different sizes or angles do not share one setting plate."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.export_first_frame import opens_on_a_picture
from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.place_setting import camera_reading, plates_of_place, setting_of
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# From this many shots in a scene on the same plates, the scene covers its place from more than
# one camera: a scene of three shots shows a far, a middle and a close size (drama-shots).
MIN_SHOTS = 3

# A scene and its place.
_Key = tuple[str, str]
# A shot with its place in the shot list, and the ids of the plates it is sent.
_Sent = tuple[int, Shot, tuple[str, ...]]
_Group = list[tuple[int, Shot]]


def shared_setting(subject: Subject) -> list[Issue]:
    """SHT-081: a plate shows its place from one camera, and the shots sent it as their setting
    open on that camera, so shots of other sizes or angles need a view of their own.
    """
    scenes = _scenes(subject)
    if not scenes:
        raise Unavailable(
            f"no scene has {MIN_SHOTS} generated shots that take a setting plate of its place"
        )
    issues = [
        issue
        for (scene, place), sent in scenes.items()
        for plates, shots in _by_plates(sent).items()
        if len(shots) > 1 and (issue := _issue(subject, scene, place, plates, shots)) is not None
    ]
    LOG.debug("%s: %d scenes read, %d told", subject.package.package_id, len(scenes), len(issues))
    return issues


def _scenes(subject: Subject) -> dict[_Key, list[_Sent]]:
    """The shots of each scene of at least MIN_SHOTS that are sent a plate of its place."""
    package, families = subject.package, subject.catalog.families
    places = {scene.id: scene.location_id for scene in package.scenes}
    found: dict[_Key, list[_Sent]] = {}
    for position, shot in enumerate(package.shots):
        place = places.get(shot.scene_id)
        # A window plays another shot's take and sends no plate of its own.
        if place is None or not shot.makes_request or opens_on_a_picture(shot):
            continue
        plates = plates_of_place(package, place)
        sent = setting_of(plates, shot, families).plates if plates else ()
        if sent:
            found.setdefault((shot.scene_id, place), []).append(
                (position, shot, tuple(each.id for each in sent))
            )
    return {key: sent for key, sent in found.items() if len(sent) >= MIN_SHOTS}


def _by_plates(sent: list[_Sent]) -> dict[tuple[str, ...], _Group]:
    found: dict[tuple[str, ...], _Group] = {}
    for position, shot, plates in sent:
        found.setdefault(plates, []).append((position, shot))
    return found


def _issue(
    subject: Subject, scene: str, place: str, plates: tuple[str, ...], shots: _Group
) -> Issue | None:
    families = subject.catalog.families
    readings = [camera_reading(shot, families) for _, shot in shots]
    differing = next((at for at, each in enumerate(readings) if each != readings[0]), None)
    if differing is None:
        return None
    position, shot = shots[differing]
    ids = [shown(each.id) for _, each in shots]
    sent = [shown(each) for each in plates]
    noun = "plate" if len(sent) == 1 else "plates"
    camera = shot.camera
    said = [] if camera is None else [camera.size, camera.angle]
    words = ", ".join(part for part in said if part)
    return Issue(
        f"shots[{position}].camera",
        f"Shots {_and(ids)} of the scene {shown(scene)} are in different sizes or angles and "
        f"all take the {noun} {_and(sent)} as their setting.",
        f"shots[{position}].camera is {shown(words)}, as against the camera of {ids[0]}; "
        f"{_and(ids)} are sent the same {noun} of the location {shown(place)}",
        FixKind.CREATIVE,
        "Plan a view of the place for each camera the scene needs (an asset of the place with a "
        "place_view, made from its plate), or name the view in place_view of the shot.",
    )


def _and(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
