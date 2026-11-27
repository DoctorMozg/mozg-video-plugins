"""CHR-009: the brief of a generated asset repeats the identity anchors of its character."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_text import holds_run, words_of
from dramakit.package import Asset, Character, Look, Package, StateStarted
from dramakit.package_staged import is_written
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)

# How much of a brief a finding quotes; the anchors it lacks are what the reader looks for.
BRIEF_SHOWN_LIMIT = 100


@dataclass(frozen=True)
class Anchor:
    """One identity anchor of a character and the words that must stand together in a brief."""

    field: str
    value: str
    words: tuple[str, ...]
    # The same anchor as a state of the episode words it: a brief of that state may repeat either.
    also: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        if not self.words:
            raise ValueError(f"the anchor {self.field!r} has no words to look for in a brief")


class Owner(NamedTuple):
    """A character that carries anchors, or one of its looks, with where each anchor is written."""

    id: str
    anchors: list[Anchor]
    places: dict[str, str]
    look: str | None = None


class Described(NamedTuple):
    """A generated asset with the brief that describes an anchored character."""

    position: int
    asset_id: str
    brief: str
    owner: Owner


def anchors_of(
    character: Character, look: Look | None = None, states: Sequence[StateStarted] = ()
) -> list[Anchor]:
    """The anchors a character carries in the order of the contract, those a look replaces
    included; empty ones are left out. `states` are the ones the episode starts: each gives the
    words it sets for an anchor as another way to repeat it.
    """
    if character.identity_anchors is None:
        return []
    values = asdict(character.identity_anchors)
    if look is not None:
        values |= _worn(look)
    found = []
    for name, value in values.items():
        words = tuple(words_of(value)) if isinstance(value, str) else ()
        if words:
            found.append(Anchor(field=name, value=value, words=words, also=_set_by(states, name)))
    return found


def _set_by(states: Sequence[StateStarted], field: str) -> tuple[tuple[str, ...], ...]:
    given = (getattr(each.changes, field, None) for each in states if each.changes is not None)
    return tuple(tuple(words_of(value)) for value in given if isinstance(value, str))


def missing_from(brief: str, anchors: Sequence[Anchor]) -> list[Anchor]:
    """The anchors whose words do not stand together, in order, anywhere in the brief."""
    words = words_of(brief)
    return [
        each
        for each in anchors
        if not any(holds_run(words, run) for run in (each.words, *each.also))
    ]


def anchors_verbatim(subject: Subject) -> list[Issue]:
    """CHR-009: each generated asset of an anchored character, or of its look, repeats every
    anchor word for word.
    """
    package = subject.package
    owners = _owners(package)
    if not owners:
        raise Unavailable("no character carries identity anchors to repeat")
    described = [
        each
        for position, asset in enumerate(package.assets)
        if (each := _described(position, asset, owners)) is not None
    ]
    LOG.debug("%d briefs of %d anchored characters and looks", len(described), len(owners))
    return [
        _issue(each, missing)
        for each in described
        if (missing := missing_from(each.brief, each.owner.anchors))
    ]


def states_started(package: Package) -> tuple[StateStarted, ...]:
    """The states the episode starts; none while the delta is not written, as in the bible stage."""
    if not is_written(package, "series_delta") or package.series_delta is None:
        return ()
    return package.series_delta.states_started


def _owners(package: Package) -> dict[str, Owner]:
    """The characters that carry anchors, and their looks, by id; one listed twice counts once."""
    started = states_started(package)
    owners: dict[str, Owner] = {}
    for position, character in enumerate(package.characters):
        states = [each for each in started if each.subject == character.id]
        anchors = anchors_of(character, states=states)
        if not anchors or character.id in owners:
            continue
        owners[character.id] = _character_owner(position, character, anchors)
        for place, look in enumerate(character.looks):
            owners.setdefault(look.id, _look_owner(position, place, character, look, states))
    return owners


def _worn(look: Look) -> dict[str, str]:
    """The anchors a look replaces: its outfit always, its hair when it sets one."""
    worn = {"outfit": look.outfit}
    if look.hair is not None:
        worn["hair"] = look.hair
    return worn


def _character_owner(position: int, character: Character, anchors: list[Anchor]) -> Owner:
    written = f"characters[{position}].identity_anchors"
    return Owner(character.id, anchors, {each.field: f"{written}.{each.field}" for each in anchors})


def _look_owner(
    position: int, place: int, character: Character, look: Look, states: Sequence[StateStarted]
) -> Owner:
    anchors = anchors_of(character, look, states)
    worn = _worn(look)
    places = {
        each.field: (
            f"characters[{position}].looks[{place}].{each.field}"
            if each.field in worn
            else f"characters[{position}].identity_anchors.{each.field}"
        )
        for each in anchors
    }
    return Owner(character.id, anchors, places, look.id)


def _described(position: int, asset: Asset, owners: dict[str, Owner]) -> Described | None:
    """The asset with its brief, if it is generated from it and shows an anchored character."""
    brief, subject_id = asset.brief, asset.subject_id
    if asset.source is not Provision.GENERATE or subject_id is None:
        return None
    if brief is None or is_blank(brief) or subject_id not in owners:
        return None
    return Described(position, asset.id, brief, owners[subject_id])


def _issue(described: Described, missing: list[Anchor]) -> Issue:
    path = f"assets[{described.position}].brief"
    owner = described.owner
    listed = ", ".join(f"{each.field} {shown(each.value)}" for each in missing)
    lacks = ", ".join(owner.places[each.field] for each in missing)
    worn = "" if owner.look is None else f" in the look {shown(owner.look)}"
    return Issue(
        path=path,
        message=f"The brief of asset {shown(described.asset_id)} does not repeat the identity "
        f"anchors of {shown(owner.id)}{worn} word for word: {listed}.",
        quote=f"{path} is {shown(described.brief, BRIEF_SHOWN_LIMIT)} and it lacks {lacks}",
        fix_kind=FixKind.MECHANICAL,
        suggested_fix=f"Add to the brief of {shown(described.asset_id)}, word for word: "
        f"{'; '.join(repr(each.value) for each in missing)}.",
    )
