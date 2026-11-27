"""The identity anchors of a series character as its state in force changes them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from dramakit.package import Character, IdentityAnchors, Package
from dramakit.series_model import SeriesCharacter, SubjectState
from dramakit.series_subject import CanonFacts

# The anchors a state may replace or drop; the others are fixed for the life of the character.
STATE_ANCHORS = ("hair", "outfit", "base_expression", "build")


@dataclass(frozen=True)
class StateAnchors:
    """The anchors a state sets and the ones it drops, each taken from the nearest state along
    the parents that names it; an anchor a state both sets and drops is set."""

    set: Mapping[str, str]
    dropped: frozenset[str]


def anchors_of(state: SubjectState | None, held: SeriesCharacter) -> StateAnchors:
    by_id = {each.id: each for each in held.states}
    found: dict[str, str] = {}
    dropped: set[str] = set()
    seen: set[str] = set()
    while state is not None and state.id not in seen:
        seen.add(state.id)
        changes = state.changes
        if changes is not None:
            for name in STATE_ANCHORS:
                if name in found or name in dropped:
                    continue
                value = getattr(changes, name)
                if value is not None:
                    found[name] = value
                elif name in changes.drops:
                    dropped.add(name)
        state = None if state.parent is None else by_id.get(state.parent)
    return StateAnchors(MappingProxyType(found), frozenset(dropped))


def in_state(character: Character, anchors: StateAnchors) -> Character:
    """The character with the anchors of the state in place: replaced ones changed, dropped ones
    gone. A character without anchors has none to change."""
    held = character.identity_anchors
    if held is None or not (anchors.set or anchors.dropped):
        return character
    changed: IdentityAnchors = replace(
        held, **{name: None for name in anchors.dropped}, **anchors.set
    )
    return replace(character, identity_anchors=changed)


def package_in_state(package: Package, canon: CanonFacts | None) -> Package:
    """The package as an export reads it: each character of the series with the anchors of the
    state they are in as the episode starts. A package of no series comes back as it is."""
    if canon is None:
        return package
    characters = []
    for character in package.characters:
        held = canon.bible.character(character.id)
        if held is None:
            characters.append(character)
            continue
        state = canon.index.state_of(held.id, canon.start)
        characters.append(in_state(character, anchors_of(state, held)))
    return replace(package, characters=tuple(characters))
