"""SHT-040, SHT-041 and CHR-023: the looks a shot names, a join keeps and a plate shows."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_joins import Join, continuous_joins
from dramakit.package import Asset, Character, Look, Package, Shot
from dramakit.package_terms import SUPPLIED
from dramakit.shot_list import ListedShot, listed_shots, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_CUT = "change the transition to a cut"
_ANCHOR_OUTFIT = "the anchor outfit"


class _Worn(NamedTuple):
    """A look with the character who wears it, and where both stand in the package."""

    character_at: int
    character: Character
    look_at: int
    look: Look

    @property
    def path(self) -> str:
        return f"characters[{self.character_at}].looks[{self.look_at}]"


class _Plate(NamedTuple):
    """An asset with its place in the list of assets."""

    position: int
    asset: Asset

    @property
    def path(self) -> str:
        return f"assets[{self.position}]"


def shot_looks(subject: Subject) -> list[Issue]:
    """SHT-040: a look a shot names is worn by a character the shot places, one look each."""
    package = subject.package
    dressed = [listed for listed in listed_shots(package) if _names_a_look(package, listed.shot)]
    if not dressed:
        raise Unavailable("no shot of the package names a look of one of its characters")
    issues = [issue for listed in dressed for issue in _unfit_looks(package, listed)]
    LOG.debug(
        "%s: %d faults in the looks of %d shots", package.package_id, len(issues), len(dressed)
    )
    return issues


def continued_looks(subject: Subject) -> list[Issue]:
    """SHT-041: a shot that continues another dresses each character in both as it did."""
    package = subject.package
    joins = continuous_joins(main_line(package))
    if not joins:
        raise Unavailable("no shot of the package continues another, so no join can be compared")
    dressed = [
        join
        for join in joins
        if _names_a_look(package, join.earlier.shot) or _names_a_look(package, join.later.shot)
    ]
    if not dressed:
        raise Unavailable("the continuous shots name no look, so there is nothing to compare")
    issues = [issue for join in dressed for issue in _changed_looks(package, join)]
    LOG.debug("%s: %d changes of look in %d joins", package.package_id, len(issues), len(dressed))
    return issues


def look_plates(subject: Subject) -> list[Issue]:
    """CHR-023: a look of a character that has a plate has a plate of its own, made from theirs."""
    package = subject.package
    worn = [
        _Worn(character_at, character, look_at, look)
        for character_at, character in enumerate(package.characters)
        for look_at, look in enumerate(character.looks)
    ]
    if not worn:
        raise Unavailable("no character of the package has a look")
    held = [(each, plates) for each in worn if (plates := _plates_of(package, each.character.id))]
    if not held:
        raise Unavailable("no character that has a look has a plate")
    issues = [
        issue
        for each, wearer_plates in held
        if (issue := _plate_issue(package, each, wearer_plates)) is not None
    ]
    LOG.debug(
        "%s: %d of %d looks lack a plate of their own", package.package_id, len(issues), len(held)
    )
    return issues


def _names_a_look(package: Package, shot: Shot) -> bool:
    """Whether the shot names a look the package lists; any other id is for SHT-030."""
    return any(package.look(each) is not None for each in shot.looks)


def _unfit_looks(package: Package, listed: ListedShot) -> Iterator[Issue]:
    """The looks of the shot whose wearer it does not place, and a character's second look."""
    shot = listed.shot
    first: dict[str, int] = {}
    for place, look_id in enumerate(shot.looks):
        wearer = package.wearer(look_id)
        if wearer is None:
            continue
        if wearer.id not in shot.characters:
            yield _unplaced(listed, place, wearer)
            continue
        earlier = first.setdefault(wearer.id, place)
        if shot.looks[earlier] != look_id:
            yield _doubled(listed, earlier, place, wearer)


def _unplaced(listed: ListedShot, place: int, wearer: Character) -> Issue:
    path = f"{listed.path}.looks[{place}]"
    look, who = shown(listed.shot.looks[place]), shown(wearer.id)
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} names the look {look}, but {who}, who wears it, is not "
        "one of the characters of the shot.",
        f"{path} is {look}, a look of {who}, and {listed.path}.characters does not hold {who}",
        FixKind.CREATIVE,
        f"Place {who} in the shot, or take the look out of {listed.path}.looks.",
    )


def _doubled(listed: ListedShot, earlier: int, place: int, wearer: Character) -> Issue:
    path = f"{listed.path}.looks[{place}]"
    then, now = shown(listed.shot.looks[earlier]), shown(listed.shot.looks[place])
    who = shown(wearer.id)
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} names two looks of {who}, {then} and {now}, and a shot "
        "names at most one look for a character.",
        f"{listed.path}.looks[{earlier}] is {then} and {path} is {now}, both looks of {who}",
        FixKind.CREATIVE,
        f"Keep one look of {who} in the shot; to change clothes, cut to a second shot that "
        "names the other.",
    )


def _changed_looks(package: Package, join: Join) -> Iterator[Issue]:
    """The characters in both shots of the join who wear another look in the later one."""
    earlier, later = join.earlier, join.later
    for who in later.shot.characters:
        if who not in earlier.shot.characters:
            continue
        before, after = package.look_in(earlier.shot, who), package.look_in(later.shot, who)
        if _id_of(before) != _id_of(after):
            yield _look_changed(join, who, before, after)


def _look_changed(join: Join, who: str, before: Look | None, after: Look | None) -> Issue:
    earlier, later = join.earlier, join.later
    name = shown(who)
    return Issue(
        _looks_path(later, after),
        f"{shown(later.shot.id)} continues {shown(earlier.shot.id)}, but it has {name} in "
        f"{_wearing(after)} and {shown(earlier.shot.id)} has {name} in {_wearing(before)}.",
        f"{_where_named(later, after, who)} and {_where_named(earlier, before, who)}; "
        f"{later.path}.transition is 'continuous'",
        FixKind.CREATIVE,
        f"Put {name} in {_wearing(before)} in {shown(later.shot.id)}, as "
        f"{shown(earlier.shot.id)} has, or {_CUT}.",
    )


def _id_of(look: Look | None) -> str | None:
    return None if look is None else look.id


def _wearing(look: Look | None) -> str:
    return _ANCHOR_OUTFIT if look is None else f"the look {shown(look.id)}"


def _looks_path(listed: ListedShot, look: Look | None) -> str:
    """Where the shot names the look, or the list it names none in."""
    if look is None:
        return f"{listed.path}.looks"
    return f"{listed.path}.looks[{listed.shot.looks.index(look.id)}]"


def _where_named(listed: ListedShot, look: Look | None, who: str) -> str:
    if look is None:
        return f"{listed.path}.looks names no look of {shown(who)}"
    return f"{_looks_path(listed, look)} is {shown(look.id)}"


def _plates_of(package: Package, subject_id: str) -> list[_Plate]:
    return [
        _Plate(position, asset)
        for position, asset in enumerate(package.assets)
        if asset.subject_id == subject_id
    ]


def _plate_issue(package: Package, worn: _Worn, wearer_plates: list[_Plate]) -> Issue | None:
    """What is wrong with the plate of a look whose wearer has the plates given, if anything."""
    plates = _plates_of(package, worn.look.id)
    if not plates:
        return _no_plate(worn, wearer_plates[0])
    parents = {each.asset.id for each in wearer_plates}
    if any(_is_made_from(each.asset, parents) for each in plates):
        return None
    return _not_made_from_wearer(worn, plates[0], wearer_plates[0])


def _is_made_from(asset: Asset, parents: set[str]) -> bool:
    """A supplied photo needs no parent; a generated plate must start from one of the parents."""
    return asset.source in SUPPLIED or not parents.isdisjoint(asset.depends_on)


def _no_plate(worn: _Worn, wearer_plate: _Plate) -> Issue:
    path = f"{worn.path}.id"
    look, who, plate = shown(worn.look.id), shown(worn.character.id), shown(wearer_plate.asset.id)
    return Issue(
        path,
        f"The look {look} of {who} has no plate of its own, though {who} has the plate {plate}.",
        f"{path} is {look}; no assets[].subject_id is {look}, and "
        f"{wearer_plate.path}.subject_id is {who}",
        FixKind.CREATIVE,
        f"Add an asset that shows {look} and lists a plate of {who}, such as {plate}, in its "
        "depends_on, or supply a photo of the look.",
    )


def _not_made_from_wearer(worn: _Worn, plate: _Plate, wearer_plate: _Plate) -> Issue:
    path = f"{plate.path}.depends_on"
    look, who = shown(worn.look.id), shown(worn.character.id)
    return Issue(
        path,
        f"The plate {shown(plate.asset.id)} of the look {look} is not made from a plate of {who}.",
        f"{plate.path}.subject_id is {look} and {path} holds no asset that shows {who}",
        FixKind.CREATIVE,
        f"List a plate of {who}, such as {shown(wearer_plate.asset.id)}, in the depends_on of "
        f"{shown(plate.asset.id)}, or supply a photo of the look.",
    )
