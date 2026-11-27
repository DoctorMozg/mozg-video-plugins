"""Who and what the picture of a shot shows, as the package states it."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

from dramakit.package import Character, Location, Look, Package, Prop, Shot, StagedSubject
from dramakit.package_terms import CameraSide, Face
from dramakit.shot_subjects import subjects_of

LOG = logging.getLogger(__name__)


class PictureKind(StrEnum):
    """A frame is one moment, so it shows who the staging places; a take lasts, and whoever the shot
    lists and the staging leaves out may walk into it.
    """

    FRAME = "frame"
    TAKE = "take"


@dataclass(frozen=True)
class Pictured:
    """A character in the picture, the look they wear and how the staging rules their face."""

    character: Character
    staged: StagedSubject | None
    look: Look | None

    @property
    def face(self) -> Face | None:
        return None if self.staged is None else self.staged.face

    @property
    def seen_in(self) -> str | None:
        return None if self.staged is None else self.staged.seen_in


@dataclass(frozen=True)
class ShotPicture:
    people: tuple[Pictured, ...]
    props: tuple[Prop, ...]
    place: Location | None
    # The side of the line of action the camera stands on; None when the shot has no staging.
    camera_side: CameraSide | None = None

    @property
    def measure(self) -> Character | None:
        """The first person of the picture who has a height, which a size is measured against."""
        return next((each.character for each in self.people if each.character.has_height), None)


def picture_of(package: Package, shot: Shot, kind: PictureKind) -> ShotPicture:
    """The people, props and place of a shot. The staging says who is in the frame and in which
    order; a take then adds the characters it lists and does not place, and a shot with no staging
    names its characters, none of them with a ruled face.
    """
    in_shot = subjects_of(package, shot)
    if shot.staging is None:
        people = tuple(_unplaced(package, shot, in_shot.characters, ()))
    else:
        placed = _staged(package, shot, shot.staging.subjects)
        walking_in = (
            _unplaced(package, shot, in_shot.characters, placed) if kind is PictureKind.TAKE else ()
        )
        people = (*placed, *walking_in)
    LOG.debug(
        "shot %s %s: %d people, %d props in the picture",
        shot.id,
        kind.value,
        len(people),
        len(in_shot.props),
    )
    side = None if shot.staging is None else shot.staging.camera_side
    return ShotPicture(people, in_shot.props, in_shot.location, side)


def _staged(
    package: Package, shot: Shot, staged: tuple[StagedSubject, ...]
) -> tuple[Pictured, ...]:
    found = ((package.character(each.id), each) for each in staged)
    return tuple(
        Pictured(character, each, package.look_in(shot, character.id))
        for character, each in found
        if character is not None
    )


def _unplaced(
    package: Package, shot: Shot, listed: tuple[Character, ...], placed: tuple[Pictured, ...]
) -> tuple[Pictured, ...]:
    """The listed characters the staging does not place, in the order the shot lists them."""
    seen = {each.character.id for each in placed}
    return tuple(
        Pictured(each, None, package.look_in(shot, each.id))
        for each in listed
        if each.id not in seen
    )
