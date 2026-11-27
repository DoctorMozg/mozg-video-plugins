"""The scope of a tracked state: the one it names wins, otherwise the name of the state decides."""

from __future__ import annotations

import pytest
from dramakit.package import TrackedState
from dramakit.package_terms import StateScope
from dramakit.state_scope import SCENE_KINDS, StateKind, implied_scope, scope_of


def tracked(state: str, scope: StateScope | None = None) -> TrackedState:
    return TrackedState(id="boat", state=state, level=1, scope=scope)


SCENE_NAMES = [
    "position",
    "pose",
    "mood",
    "held",
    "grip",
    "wetness",
    "dirt",
    "mud",
    "open",
    "shut",
    "lit",
    "unlit",
    "empty",
    "fullness",
    "Wet Clothes",
    "  MOOD  ",
    "door open",
    "half-full",
    "the coat's dirtiness",
]
FILM_NAMES = [
    "wound",
    "injuries",
    "damage",
    "health",
    "condition",
    "integrity",
    "distance travelled",
    "light",
    "stain",
    "dust",
    "openings",
    "",
    "   ",
]
TWO_KINDS = ["wet wound", "damaged door, open", "injured and lying in position"]


class TestTheScopeNamed:
    @pytest.mark.parametrize(
        ("state", "scope"),
        [
            pytest.param("wound", StateScope.SCENE, id="a wound kept to its scene"),
            pytest.param("mood", StateScope.FILM, id="a mood kept for the film"),
            pytest.param("condition", StateScope.SCENE, id="a name of no kind kept to its scene"),
        ],
    )
    def test_a_named_scope_wins_over_the_name_of_the_state(
        self, state: str, scope: StateScope
    ) -> None:
        assert scope_of(tracked(state, scope)) is scope

    @pytest.mark.parametrize(
        ("state", "scope"),
        [("mood", StateScope.SCENE), ("condition", StateScope.FILM)],
    )
    def test_without_one_the_name_of_the_state_decides(self, state: str, scope: StateScope) -> None:
        assert scope_of(tracked(state)) is scope

    @pytest.mark.parametrize("value", ["condition", None, {"state": "mood"}])
    def test_anything_but_a_tracked_state_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the scope is read from a tracked state"):
            scope_of(value)  # type: ignore[arg-type]


class TestTheScopeImplied:
    @pytest.mark.parametrize("name", SCENE_NAMES)
    def test_a_name_of_a_passing_kind_holds_for_its_scene(self, name: str) -> None:
        assert implied_scope(name) is StateScope.SCENE

    @pytest.mark.parametrize("name", FILM_NAMES)
    def test_a_wound_damage_or_a_name_of_no_kind_holds_for_the_film(self, name: str) -> None:
        assert implied_scope(name) is StateScope.FILM

    @pytest.mark.parametrize("name", TWO_KINDS)
    def test_a_name_with_a_word_that_holds_for_the_film_holds_for_the_film(self, name: str) -> None:
        assert implied_scope(name) is StateScope.FILM

    @pytest.mark.parametrize("value", [None, 3, ["mood"]])
    def test_a_name_that_is_no_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the name of a tracked state must be text"):
            implied_scope(value)  # type: ignore[arg-type]


class TestTheKinds:
    def test_the_passing_kinds_are_the_owners_default(self) -> None:
        default = {
            StateKind.POSITION,
            StateKind.MOOD,
            StateKind.HELD,
            StateKind.WET_OR_DIRTY,
            StateKind.OPEN_OR_CLOSED,
            StateKind.LIT,
            StateKind.EMPTY_OR_FULL,
        }

        assert default == SCENE_KINDS

    @pytest.mark.parametrize("kind", [StateKind.WOUND, StateKind.WEAR])
    def test_a_wound_and_wear_hold_for_the_film(self, kind: StateKind) -> None:
        assert kind not in SCENE_KINDS
