"""SHT-073: a key shot differs in size from both neighbours and holds longest in its scene.

The harbour example plays s01 wide and s02 medium in sc1, then s03 and s04 wide in sc2, all 4 s.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_key_shots import key_shots
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from plan_docs import Json
from take_docs import reuse_of, windowed

MakeSubject = Callable[..., Subject]

# s02 is a medium between two wide shots and lasts a second longer than s01, so as the turn it
# holds on both counts.
HELD_TURN: Json = {"shots[1].key": "turn", "shots[1].planned_s": 5}


def found(make_subject: MakeSubject, edits: Json, catalog: Catalog | None = None) -> list[str]:
    return paths(key_shots(make_subject(edits, catalog=catalog)))


class TestWhatTheCheckNeeds:
    def test_a_plan_with_no_key_shot_has_nothing_to_check(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match=r"no shot of the plan is marked as a key shot"):
            key_shots(make_subject())

    def test_a_key_shot_that_differs_in_size_and_holds_longest_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, HELD_TURN) == []


class TestTheSizeOfAKeyShot:
    def test_a_key_shot_the_size_of_its_neighbour_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[3].key": "ending", "shots[3].planned_s": 5}

        assert found(make_subject, edits) == ["shots[3].camera.size"]

    def test_both_neighbours_of_the_same_size_are_named_in_one_finding(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[2].key": "turn", "shots[2].planned_s": 5, "shots[1].camera.size": "wide"}

        issue = one(key_shots(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "shots[2].camera.size",
            "Key shot 's03' (turn) is 'wide', as 's02' and 's04' beside it, so the cut does not "
            "set it apart.",
        )

    def test_the_opening_has_one_neighbour_only(self, make_subject: MakeSubject) -> None:
        edits = {"shots[0].key": "opening", "shots[0].planned_s": 5}

        assert found(make_subject, edits) == []

    def test_a_key_shot_that_names_no_size_is_not_compared(self, make_subject: MakeSubject) -> None:
        edits = {"shots[3].key": "ending", "shots[3].planned_s": 5, "shots[3].camera": None}

        assert found(make_subject, edits) == []

    def test_a_window_of_a_take_has_the_size_of_the_take(self, make_subject: MakeSubject) -> None:
        edits = {
            **{f"shots[0].{name}": value for name, value in windowed(0, 4, take_s=8).items()},
            **{f"shots[1].{name}": value for name, value in reuse_of("s01", 4, 8).items()},
            "shots[1].key": "turn",
        }

        assert "shots[1].camera.size" in found(make_subject, edits)

    def test_the_finding_says_what_is_alike_and_how_to_set_it_apart(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(key_shots(make_subject({"shots[3].key": "ending", "shots[3].planned_s": 5})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[].camera.size of 's04' is 'wide', the same as 's03' next to it in play "
            "order; a key shot differs in size from both neighbours",
            FixKind.CREATIVE,
            "Give 's04' a size that neither neighbour has, or change the size of 's03'.",
        )


class TestTheHoldOfAKeyShot:
    @pytest.mark.parametrize(
        ("planned", "flagged"),
        [
            pytest.param(4, True, id="as long as its rival"),
            pytest.param(4.04, True, id="within one frame of its rival"),
            pytest.param(3, True, id="shorter"),
            pytest.param(4.5, False, id="longer by more than a frame"),
        ],
    )
    def test_a_key_shot_holds_longer_than_every_other_shot_of_its_scene(
        self, make_subject: MakeSubject, planned: float, flagged: bool
    ) -> None:
        edits = {"shots[1].key": "turn", "shots[1].planned_s": planned}

        assert found(make_subject, edits) == (["shots[1].planned_s"] if flagged else [])

    def test_a_longer_shot_of_another_scene_is_no_rival(self, make_subject: MakeSubject) -> None:
        edits = {**HELD_TURN, "shots[2].planned_s": 8}

        assert found(make_subject, edits) == []

    def test_the_frame_is_the_one_of_the_generator_of_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        edits = {"shots[1].key": "turn", "shots[1].planned_s": 4.06}
        slow = with_generator(shipped_catalog, output_fps=12)

        assert (found(make_subject, edits), found(make_subject, edits, slow)) == (
            [],
            ["shots[1].planned_s"],
        )

    def test_the_finding_names_the_longest_rival_and_the_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(key_shots(make_subject({"shots[0].key": "opening", "shots[1].planned_s": 6})))

        assert (issue.message, issue.suggested_fix) == (
            "Key shot 's01' (opening) lasts 4 s, and 's02' of scene 'sc1' lasts 6 s, so it is not "
            "the longest hold of its scene.",
            "Lengthen 's01', or shorten 's02', so the key shot holds longest.",
        )

    def test_each_key_shot_is_held_to_both_counts(self, make_subject: MakeSubject) -> None:
        edits = {**HELD_TURN, "shots[0].key": "opening", "shots[3].key": "ending"}

        assert found(make_subject, edits) == [
            "shots[0].planned_s",
            "shots[3].camera.size",
            "shots[3].planned_s",
        ]

    def test_an_insert_is_no_rival_of_the_shot_it_covers(self, make_subject: MakeSubject) -> None:
        edits = {
            **HELD_TURN,
            "shots[0].insert_over": "s02",
            "shots[0].at_s": 1,
            "shots[0].order": 3,
            "shots[1].order": 1,
            "shots[0].planned_s": 6,
        }

        assert found(make_subject, edits) == []
