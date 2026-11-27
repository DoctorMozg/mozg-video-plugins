"""SHT-033: a scene takes place where each of its beats does."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.allowance import Allowance, allow_issue
from dramakit.findings import FixKind, Issue
from dramakit.package import Beat, Package, Scene
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped

LOG = logging.getLogger(__name__)

_FIX = (
    "Name the same location on the scene and on the beat, or split the scene so that each "
    "scene holds the beats of one place."
)


@dataclass(frozen=True)
class _Held:
    """A beat a scene lists, with the places the scene and the beat name."""

    scene_at: int
    scene: Scene
    link: int
    beat: Beat
    scene_place: str
    beat_place: str


def beat_scene_places(subject: Subject) -> list[Issue]:
    """SHT-033: each beat of a scene that names another location than the scene, since the
    location budget counts a piece by its scenes and the picture follows the beats.
    """
    package = subject.package
    held = list(_held(package))
    if not held:
        raise Unavailable(
            "no scene names a location together with a beat that names one, "
            "so no two places can be compared"
        )
    issues = [
        _apart(each, package.brief.allowances)
        for each in held
        if each.beat_place != each.scene_place
    ]
    LOG.debug(
        "%s: %d of %d beats part from the place of their scene",
        package.package_id,
        len(issues),
        len(held),
    )
    return issues


def _held(package: Package) -> Iterator[_Held]:
    for scene_at, scene in enumerate(package.scenes):
        if scene.location_id is None:
            continue
        for link, beat_id in enumerate(scene.beat_ids):
            # A beat that does not exist is for the reference check to name.
            beat = package.beat(beat_id)
            if beat is not None and beat.location_id is not None:
                yield _Held(scene_at, scene, link, beat, scene.location_id, beat.location_id)


def _apart(each: _Held, allowances: tuple[Allowance, ...]) -> Issue:
    scene_id, beat_id = _shown(each.scene.id), _shown(each.beat.id)
    place, elsewhere = _shown(each.scene_place), _shown(each.beat_place)
    issue = Issue(
        f"scenes[{each.scene_at}].beat_ids[{each.link}]",
        f"Scene {scene_id} takes place at {place}, but its beat {beat_id} takes place at "
        f"{elsewhere}.",
        f"scenes[{each.scene_at}].location_id is {place}; the beat {beat_id} of script.beats "
        f"names the location {elsewhere}",
        FixKind.CREATIVE,
        _FIX,
    )
    ids = (each.scene.id, each.beat.id, each.scene_place, each.beat_place)
    return allow_issue(issue, "SHT-033", allowances, ids)


def _shown(text: str) -> str:
    return clipped(text, SHOWN_LIMIT)
