"""The location, characters, looks and props a shot shows, which its plates are picked by."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TypeVar

from dramakit.package import Character, Location, Look, Package, Prop, Shot

T = TypeVar("T", Character, Prop)


def _no_looks() -> Mapping[str, Look]:
    return MappingProxyType({})


@dataclass(frozen=True)
class ShotSubjects:
    """What the package declares of the subjects a shot shows."""

    location: Location | None
    characters: tuple[Character, ...]
    props: tuple[Prop, ...]
    # The look each character wears in the shot, by character id; `ids` does not list looks.
    looks: Mapping[str, Look] = field(default_factory=_no_looks)

    @property
    def ids(self) -> tuple[str, ...]:
        """The ids of the subjects, the location first, as their plates are sent."""
        place = () if self.location is None else (self.location.id,)
        return (*place, *(each.id for each in self.characters), *(each.id for each in self.props))


def subjects_of(package: Package, shot: Shot) -> ShotSubjects:
    """The subjects of a shot that the package declares; an id it lacks is the reference check's."""
    scene = package.scene(shot.scene_id)
    location = (
        None if scene is None or scene.location_id is None else package.location(scene.location_id)
    )
    characters = _declared(shot.characters, package.character)
    return ShotSubjects(
        location=location,
        characters=characters,
        props=_declared(shot.props, package.prop),
        looks=_worn(package, shot, characters),
    )


def _declared(ids: tuple[str, ...], find: Callable[[str], T | None]) -> tuple[T, ...]:
    return tuple(found for name in ids if (found := find(name)) is not None)


def _worn(package: Package, shot: Shot, characters: tuple[Character, ...]) -> Mapping[str, Look]:
    """The look the shot names for each character, left out where it names none."""
    named = ((each.id, package.look_in(shot, each.id)) for each in characters)
    return MappingProxyType({who: look for who, look in named if look is not None})
