"""CHR-022: every character, look, location and prop of the bible is shown by some shot."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import anchors_of
from dramakit.package import Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


class _Kind(NamedTuple):
    noun: str
    shown_by: str
    fix: str


_CHARACTER = _Kind(
    "Character",
    "shots[].characters or shots[].staging.subjects[].id",
    "Place the character in a shot, or take it out of the bible.",
)
_LOOK = _Kind(
    "Look",
    "shots[].looks",
    "Name the look in a shot, or take it out of the bible.",
)
_LOCATION = _Kind(
    "Location",
    "scenes[].location_id of a scene that holds a shot",
    "Set the location on a scene that holds a shot, or take it out of the bible.",
)
_PROP = _Kind(
    "Prop",
    "shots[].props or shots[].staging.subjects[].id",
    "Show the prop in a shot, or take it out of the bible.",
)


class _Record(NamedTuple):
    """A record of the bible with where it stands in the package, such as `props[1]`."""

    kind: _Kind
    where: str
    id: str

    @property
    def path(self) -> str:
        return f"{self.where}.id"


def subjects_shown(subject: Subject) -> list[Issue]:
    """CHR-022: each location, prop, look and character to be drawn is in a shot."""
    package = subject.package
    if not package.shots:
        raise Unavailable("the package lists no shot")
    owed = list(_owed(package))
    if not owed:
        raise Unavailable(
            "the bible lists no location, no prop, no look and no character with an identity anchor"
        )
    in_shots = _in_shots(package)
    issues = [_unshown(record) for record in owed if record.id not in in_shots]
    LOG.debug(
        "%s: %d of %d records of the bible are in no shot",
        package.package_id,
        len(issues),
        len(owed),
    )
    return issues


def _owed(package: Package) -> Iterator[_Record]:
    """The records a shot is owed; a character without an anchor is only heard or only named."""
    for position, character in enumerate(package.characters):
        here = f"characters[{position}]"
        if anchors_of(character):
            yield _Record(_CHARACTER, here, character.id)
        for place, look in enumerate(character.looks):
            yield _Record(_LOOK, f"{here}.looks[{place}]", look.id)
    for position, location in enumerate(package.locations):
        yield _Record(_LOCATION, f"locations[{position}]", location.id)
    for position, prop in enumerate(package.props):
        yield _Record(_PROP, f"props[{position}]", prop.id)


def _in_shots(package: Package) -> set[str]:
    """The ids that shots list, stage or name as a look, and the locations of the scenes that
    hold a shot.
    """
    found: set[str] = set()
    for shot in package.shots:
        found.update(shot.characters, shot.looks, shot.props)
        if shot.staging is not None:
            found.update(staged.id for staged in shot.staging.subjects)
        scene = package.scene(shot.scene_id)
        if scene is not None and scene.location_id is not None:
            found.add(scene.location_id)
    return found


def _unshown(record: _Record) -> Issue:
    kind, name = record.kind, shown(record.id)
    return Issue(
        record.path,
        f"{kind.noun} {name} is in the bible and no shot shows it.",
        f"{record.path} is {name}; no {kind.shown_by} is {name}",
        FixKind.CREATIVE,
        kind.fix,
    )
