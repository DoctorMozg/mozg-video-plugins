"""SHT-099: a tight take of a place with no close view, and no first frame over the plate, would
draw its set from words alone, which `falkit plan check` refuses."""

from __future__ import annotations

import logging

from dramakit.export_face_out import gets_a_frame
from dramakit.export_tightness import is_tight, leaves_set_unseen
from dramakit.findings import FixKind, Issue
from dramakit.place_setting import plates_of_place, setting_of
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.shot_picture import PictureKind, picture_of
from dramakit.shot_subjects import subjects_of
from dramakit.subject import Subject
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def tight_set(subject: Subject) -> list[Issue]:
    """SHT-099: each generated shot held tight (a close size, an insert, or faces cut off by the
    frame) in a place that has plates but no close view, and that opens on no picture."""
    package, families = subject.package, subject.catalog.families
    issues = []
    for listed in generated_shots(package):
        shot = listed.shot
        # The exporter draws a first frame for a face out of frame, so that take is sent a picture.
        if gets_a_frame(shot):
            continue
        place = subjects_of(package, shot).location
        if place is None:
            continue
        plates = plates_of_place(package, place.id)
        setting = setting_of(plates, shot, families)
        if not plates or setting.refusal is not None:
            continue
        people = picture_of(package, shot, PictureKind.TAKE).people
        tight = is_tight(shot, families.camera.close_sizes, people)
        if leaves_set_unseen(shot, tight, setting.view):
            issues.append(_unseen(listed, place.id))
    LOG.debug("%d generated shots are tight in a place with no close view", len(issues))
    return issues


def _unseen(listed: ListedShot, place_id: str) -> Issue:
    return Issue(
        listed.path,
        f"Shot {shown(listed.shot.id)} is held tight, so it is sent no wide picture of "
        f"{shown(place_id)}, and the take would draw its set from words alone; "
        "`falkit plan check` refuses such a take.",
        f"{listed.path} is tight, its place has no close view and it opens on no first frame",
        FixKind.CREATIVE,
        f"Give {shown(place_id)} a close view, or open the shot on a first frame drawn over the "
        "plate.",
    )
