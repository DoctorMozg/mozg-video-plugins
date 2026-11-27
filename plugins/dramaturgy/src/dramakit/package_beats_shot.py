"""SHT-031: every beat of the script map has a shot, and every shot says which beat it serves."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def beats_shot(subject: Subject) -> list[Issue]:
    """SHT-031: no beat is left without a shot, and no shot is left without a beat."""
    package = subject.package
    if not package.script.beats and not package.shots:
        raise Unavailable("the package lists no beat and no shot")
    issues = [*_shots_without_beat(package), *_beats_without_shot(package)]
    LOG.debug("%s: %d faults in the coverage of the beats", package.package_id, len(issues))
    return issues


def _shots_without_beat(package: Package) -> Iterator[Issue]:
    for index, shot in enumerate(package.shots):
        if shot.beat_id is None:
            path = f"shots[{index}].beat_id"
            yield Issue(
                path,
                f"Shot {shown(shot.id)} names no beat, so nothing says which beat it serves.",
                f"{path} is not set; each shot serves one beat of the script map, and the checks "
                "that read the beats of a shot skip it",
                FixKind.CREATIVE,
                "Set beat_id to the beat the shot serves, or cut the shot.",
            )


def _beats_without_shot(package: Package) -> Iterator[Issue]:
    served = {shot.beat_id for shot in package.shots}
    for index, beat in enumerate(package.script.beats):
        if beat.id not in served:
            path = f"script.beats[{index}].id"
            yield Issue(
                path,
                f"Beat {shown(beat.id)} has no shot, so the plan never shows it.",
                f"{path} is {shown(beat.id)}; no shots[].beat_id is {shown(beat.id)}",
                FixKind.CREATIVE,
                f"Add a shot for the beat {shown(beat.id)}, or set beat_id of the shot that "
                "shows it.",
            )
