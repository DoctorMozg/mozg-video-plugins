"""CHR-025: a prop shown beside a character or another prop has a size, and a character shown
beside a sized prop has a height, so that the prompt can say how big the one is next to the other.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Character, Package, Prop
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.shot_subjects import ShotSubjects, subjects_of
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# How many shots a message names before it counts the rest.
NAMED_SHOTS = 3


class Picture(NamedTuple):
    """A generated shot and the subjects its picture shows."""

    listed: ListedShot
    subjects: ShotSubjects

    @property
    def crowded(self) -> bool:
        """Whether a prop shares the picture with a character or another prop."""
        return (
            bool(self.subjects.props)
            and len(self.subjects.props) + len(self.subjects.characters) > 1
        )


def prop_sizes(subject: Subject) -> list[Issue]:
    """CHR-025: an image model draws an object whose size it is not told too large, so the size
    of a prop that shares a picture is stated, and measured against the body that shares it.
    """
    package = subject.package
    pictures = [
        Picture(listed, subjects_of(package, listed.shot)) for listed in generated_shots(package)
    ]
    crowded = [picture for picture in pictures if picture.crowded]
    if not crowded:
        raise Unavailable("no generated shot shows a prop beside a character or another prop")
    issues = [*_unsized_props(package, crowded), *_unmeasured_characters(package, crowded)]
    LOG.debug(
        "%s: %d pictures with a prop beside another subject, %d findings",
        package.package_id,
        len(crowded),
        len(issues),
    )
    return issues


def _unsized_props(package: Package, crowded: Sequence[Picture]) -> list[Issue]:
    issues = []
    for place, prop in enumerate(package.props):
        showing = [each for each in crowded if prop in each.subjects.props]
        if showing and not prop.has_size:
            issues.append(_prop_issue(place, prop, showing))
    return issues


def _unmeasured_characters(package: Package, crowded: Sequence[Picture]) -> list[Issue]:
    issues = []
    for place, character in enumerate(package.characters):
        showing = [
            each
            for each in crowded
            if character in each.subjects.characters
            and any(prop.has_size for prop in each.subjects.props)
        ]
        if showing and not character.has_height:
            issues.append(_character_issue(place, character, showing))
    return issues


class Shots(NamedTuple):
    """The shots that show a subject, as a message names them."""

    named: str
    verb: str
    paths: str


def _shots_of(pictures: Sequence[Picture]) -> Shots:
    """`the shot 'a'`, `the shots 'a' and 'b'`, or past three `the shots 'a', 'b', 'c' and 2 more`
    (the ids themselves are cut short by `shown`); the paths are those of the first three.
    """
    ids = [shown(each.listed.shot.id) for each in pictures]
    paths = ", ".join(each.listed.path for each in pictures[:NAMED_SHOTS])
    if len(ids) == 1:
        return Shots(f"the shot {ids[0]}", "shows", paths)
    more = len(ids) - NAMED_SHOTS
    if more <= 0:
        return Shots(f"the shots {and_list(ids)}", "show", paths)
    return Shots(f"the shots {', '.join(ids[:NAMED_SHOTS])} and {more} more", "show", paths)


def _prop_issue(place: int, prop: Prop, pictures: Sequence[Picture]) -> Issue:
    path, shots = f"props[{place}].size_cm", _shots_of(pictures)
    return Issue(
        path,
        f"The prop {shown(prop.id)} has no size, yet {shots.named} {shots.verb} it with a "
        "character or another prop, so no prompt says how big it is and the model draws it at a "
        "size of its own.",
        f"props[{place}] has no size_cm and no size_axis; {shots.paths} {shots.verb} it beside "
        "another subject",
        FixKind.CREATIVE,
        f"Give the prop {shown(prop.id)} a size_cm and the size_axis it is measured along "
        "(height, length or width), or keep it unsized with a reason.",
    )


def _character_issue(place: int, character: Character, pictures: Sequence[Picture]) -> Issue:
    path, shots = f"characters[{place}].height_cm", _shots_of(pictures)
    return Issue(
        path,
        f"The character {shown(character.id)} has no height, yet {shots.named} {shots.verb} "
        "them with a prop of a stated size, so the prompt cannot measure the prop against "
        "their body.",
        f"characters[{place}] has no height_cm; {shots.paths} {shots.verb} them beside a sized "
        "prop",
        FixKind.CREATIVE,
        f"Give the character {shown(character.id)} a height_cm, or keep it unset with a reason.",
    )
