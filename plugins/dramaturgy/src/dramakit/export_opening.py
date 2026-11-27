"""What a first or last frame is told of the shot that opens or ends on it: the framing, who is in
the picture, and whether their faces are seen.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass

from dramakit.export_anchors import identity_sentences
from dramakit.export_eyeline import Gaze, gazes_of, package_names
from dramakit.export_shows import lights_seen
from dramakit.export_text import text_or_none
from dramakit.export_tightness import is_tight
from dramakit.face_views import shows_face
from dramakit.package import Light, Package, Shot
from dramakit.shot_picture import Pictured, PictureKind, picture_of

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Person:
    """A character in the picture, as the prompt says them."""

    name: str
    # The identity sentences of the character in the look the shot puts them in.
    identity: tuple[str, ...]
    shows_face: bool


@dataclass(frozen=True)
class Opening:
    """The shot a frame opens or closes, as far as the picture of that moment depends on it."""

    size: str | None
    people: tuple[Person, ...]
    # Whether the package gives the place of the shot a light of its own, which a face can take.
    scene_light: bool
    # The sources of that light with their sides, as the camera of the shot sees them.
    lights: tuple[Light, ...] = ()
    # Where the eyes of each face turned to the camera go.
    gazes: tuple[Gaze, ...] = ()

    @property
    def faces(self) -> tuple[Person, ...]:
        return tuple(person for person in self.people if person.shows_face)


def opening_of(package: Package, shot: Shot, close_sizes: Collection[str] = ()) -> Opening:
    """The framing and the people of a shot. The staging says who is in the picture and how they
    turn; a shot with no staging names its characters, and none is known to show a face.
    """
    picture = picture_of(package, shot, PictureKind.FRAME)
    tight = is_tight(shot, close_sizes, picture.people)
    people = [
        _person(each, shown=each.staged is not None and shows_face(each.staged), tight=tight)
        for each in picture.people
    ]
    size = None if shot.camera is None else text_or_none(shot.camera.size)
    place = picture.place
    lights = lights_seen(place, picture.camera_side)
    scene_light = bool(lights) or (place is not None and text_or_none(place.lighting) is not None)
    LOG.debug(
        "shot %s opens a frame of %d people, %d with a face",
        shot.id,
        len(people),
        sum(p.shows_face for p in people),
    )
    gazes = gazes_of(shot, package_names(package))
    return Opening(size, tuple(people), scene_light, lights, gazes)


def _person(each: Pictured, *, shown: bool, tight: bool) -> Person:
    identity = identity_sentences(each.character, each.look, tight=tight)
    return Person(each.character.name, tuple(identity), shown)
