"""How far the level of a tracked state holds: the scope it names, else the one its name implies."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from dramakit.package import TrackedState
from dramakit.package_terms import StateScope
from dramakit.text import folded, words


class StateKind(StrEnum):
    """The kinds of state a shot can change, as the state test of the bible stage names them."""

    WOUND = "a wound"
    POSITION = "a position"
    MOOD = "a mood of one moment"
    HELD = "a held object"
    WET_OR_DIRTY = "wet or dirty"
    WEAR = "wear that a beat changes"
    OPEN_OR_CLOSED = "open or closed"
    LIT = "lit or unlit"
    EMPTY_OR_FULL = "empty or full"


# The default of 2026-11-03: these pass with their scene, while a wound, wear and any
# state of no kind hold for the film, as drama-shots tracks a wound and as every level did before.
SCENE_KINDS: frozenset[StateKind] = frozenset(
    {
        StateKind.POSITION,
        StateKind.MOOD,
        StateKind.HELD,
        StateKind.WET_OR_DIRTY,
        StateKind.OPEN_OR_CLOSED,
        StateKind.LIT,
        StateKind.EMPTY_OR_FULL,
    }
)

# The words a tracked state is named by: nouns such as health or condition, unlike the adjectives
# CHR-019 reads in bible text. Damage counts with wounds, since a crack holds for the film too.
_NAMED_BY: Mapping[StateKind, frozenset[str]] = MappingProxyType(
    {
        StateKind.WOUND: frozenset(
            {"wound", "wounds", "wounded", "injury", "injuries", "injured", "damage", "damaged"}
        ),
        StateKind.POSITION: frozenset({"position", "pose", "posture"}),
        StateKind.MOOD: frozenset({"mood", "emotion"}),
        StateKind.HELD: frozenset({"held", "holding", "grip"}),
        StateKind.WET_OR_DIRTY: frozenset(
            {"wet", "wetness", "dirt", "dirty", "dirtiness", "mud", "muddy"}
        ),
        StateKind.OPEN_OR_CLOSED: frozenset({"open", "openness", "closed", "shut"}),
        StateKind.LIT: frozenset({"lit", "unlit"}),
        StateKind.EMPTY_OR_FULL: frozenset({"empty", "emptiness", "full", "fullness"}),
    }
)

# No word names two kinds, so each word looks up the one kind it names.
_KIND_OF: Mapping[str, StateKind] = MappingProxyType(
    {word: kind for kind, named in _NAMED_BY.items() for word in named}
)


def scope_of(tracked: TrackedState) -> StateScope:
    """The scope the state names, else the one the name of the state implies."""
    if not isinstance(tracked, TrackedState):
        raise ValueError("the scope is read from a tracked state")
    return implied_scope(tracked.state) if tracked.scope is None else tracked.scope


def implied_scope(name: str) -> StateScope:
    """Scene when the name holds a word of a scene kind and none of a kind that holds for the
    film, so that a name of two kinds keeps the check across scenes; film otherwise.
    """
    if not isinstance(name, str):
        raise ValueError("the name of a tracked state must be text")
    kinds = {_KIND_OF[word] for word in words(folded(name)) if word in _KIND_OF}
    return StateScope.SCENE if kinds and kinds <= SCENE_KINDS else StateScope.FILM
