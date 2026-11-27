"""SHT-100: a close-up of a body part names a character the staging does not place, so nothing
says whether their face is in the picture."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package_terms import Premise
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.shot_picture import Pictured, PictureKind, picture_of
from dramakit.subject import Subject
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def part_faces(subject: Subject) -> list[Issue]:
    """SHT-100: each generated `body_part_closeup` shot whose take holds a character with no
    staging, whose face the export then describes and the judge then compares."""
    package = subject.package
    issues = []
    for listed in generated_shots(package):
        if Premise.BODY_PART_CLOSEUP not in listed.shot.premise:
            continue
        people = picture_of(package, listed.shot, PictureKind.TAKE).people
        loose = [each for each in people if each.staged is None]
        if loose:
            issues.append(_unstaged(listed, loose))
    LOG.debug("%d close-ups of a body part leave a face unruled", len(issues))
    return issues


def _unstaged(listed: ListedShot, loose: list[Pictured]) -> Issue:
    names = and_list([shown(each.character.name) for each in loose])
    path = f"{listed.path}.staging.subjects"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} is a close-up of a body part and does not stage {names}, "
        f"so the export describes {'their faces' if len(loose) > 1 else 'the face'} to the "
        f"generator and the judge compares {'them' if len(loose) > 1 else 'it'}: a take of "
        "hands then draws faces the shot keeps out.",
        f"{listed.path}.premise holds body_part_closeup; {path} places none of {names}",
        FixKind.CREATIVE,
        f"Stage {names} in {path} with `face` `out_of_frame` where only a hand or "
        "a sleeve shows, or without `face` where the face is to be seen.",
    )
