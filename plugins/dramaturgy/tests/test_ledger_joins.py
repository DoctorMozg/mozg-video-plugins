"""SHT-024: which shots a join ties together, and which pairs of them can be compared."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.ledger_joins import continuous_joins, is_comparable, mismatches_of
from dramakit.package import Package
from dramakit.shot_list import in_play_order
from ledger_docs import FISHERMAN, Edits, at, level, restaged, staging, tracked
from ledger_join_docs import CLOSED, NO_STATES, NOT_CLOSED, levels, same_side

MakePackage = Callable[..., Package]


def pairs(package: Package) -> list[tuple[str, str]]:
    return [
        (join.earlier.shot.id, join.later.shot.id)
        for join in continuous_joins(in_play_order(package))
    ]


class TestWhichShotsAreJoined:
    def test_the_example_joins_the_third_shot_to_the_second(
        self, make_package: MakePackage
    ) -> None:
        assert pairs(make_package()) == [("s02", "s03")]

    def test_a_shot_that_names_where_it_continues_from_is_joined_to_that_shot(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[3].transition": "continuous", "shots[3].continuity_from": "s01"}

        assert pairs(make_package(edits)) == [("s02", "s03"), ("s01", "s04")]

    def test_a_shot_that_names_no_source_continues_the_one_that_plays_before_it(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].continuity_from": None, "shots[3].transition": "continuous"}

        assert pairs(make_package(edits)) == [("s02", "s03"), ("s03", "s04")]

    def test_the_shot_before_is_the_one_that_plays_before_not_the_one_listed_before(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].continuity_from": None, "shots[2].order": 2, "shots[1].order": 3}

        assert pairs(make_package(edits)) == [("s01", "s03")]

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"shots[2].continuity_from": "s04"}, id="a shot that plays later"),
            pytest.param({"shots[2].continuity_from": "s03"}, id="the shot itself"),
            pytest.param({"shots[2].continuity_from": "s99"}, id="a shot that is not there"),
            pytest.param({"shots[2].transition": "cut"}, id="a cut"),
            pytest.param({"shots[2].transition": None}, id="no transition"),
            pytest.param(
                {"shots[2].transition": "cut", "shots[0].transition": "continuous"},
                id="the first shot",
            ),
        ],
    )
    def test_a_shot_with_nothing_before_it_to_continue_makes_no_join(
        self, make_package: MakePackage, edits: dict[str, object]
    ) -> None:
        assert pairs(make_package(edits)) == []

    def test_a_source_that_plays_later_is_not_replaced_by_the_shot_before(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].continuity_from": "s04", "shots[3].transition": "continuous"}

        assert pairs(make_package(edits)) == [("s03", "s04")]


class TestComparable:
    def test_two_staged_shots_can_be_compared(self, make_package: MakePackage) -> None:
        [join] = continuous_joins(in_play_order(make_package()))

        assert is_comparable(join) is True

    def test_shots_with_a_state_of_the_same_name_can_be_compared(
        self, make_package: MakePackage
    ) -> None:
        edits = restaged(None, None, None, None) | levels(1, 1) | {"shots[1].end_state": None}
        [join] = continuous_joins(in_play_order(make_package(edits)))

        assert is_comparable(join) is True

    def test_shots_with_a_state_each_but_not_the_same_cannot_be_compared(
        self, make_package: MakePackage
    ) -> None:
        edits = (
            restaged(None, None, None, None)
            | tracked(None, [level("boat", "condition", 1)], [level("boat", "integrity", 1)], None)
            | {"shots[1].end_state": None}
        )
        [join] = continuous_joins(in_play_order(make_package(edits)))

        assert is_comparable(join) is False

    def test_shots_with_both_states_can_be_compared(self, make_package: MakePackage) -> None:
        edits = restaged(None, None, None, None) | tracked(None, None, None, None)
        [join] = continuous_joins(in_play_order(make_package(edits)))

        assert is_comparable(join) is True

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param({"shots[1].staging": staging("a", FISHERMAN)}, id="the earlier shot"),
            pytest.param({"shots[2].staging": staging("a", FISHERMAN)}, id="the later shot"),
        ],
    )
    def test_staging_in_only_one_of_the_shots_cannot_be_compared(
        self, make_package: MakePackage, extra: Edits
    ) -> None:
        bare = restaged(None, None, None, None) | tracked(None, None, None, None)
        [join] = continuous_joins(in_play_order(make_package(bare | extra | NO_STATES)))

        assert is_comparable(join) is False

    @pytest.mark.parametrize(
        ("earlier", "later"),
        [("Condition", "condition"), ("condition", " Condition  "), ("a  B", "A b")],
    )
    def test_a_state_is_the_same_whatever_its_case_and_spacing(
        self, make_package: MakePackage, earlier: str, later: str
    ) -> None:
        edits = (
            restaged(None, None, None, None)
            | tracked(None, [level("boat", earlier, 1)], [level("boat", later, 1)], None)
            | NO_STATES
        )
        [join] = continuous_joins(in_play_order(make_package(edits)))

        assert is_comparable(join) is True

    @pytest.mark.parametrize(
        "edits",
        [
            {"shots[1].end_state": None},
            {"shots[2].start_state": None},
            {"shots[1].end_state": " "},
            {"shots[2].start_state": ""},
        ],
    )
    def test_shots_with_only_one_state_cannot_be_compared(
        self, make_package: MakePackage, edits: Edits
    ) -> None:
        bare = restaged(None, None, None, None) | tracked(None, None, None, None)
        [join] = continuous_joins(in_play_order(make_package(bare | edits)))

        assert is_comparable(join) is False


class TestWhatMismatchesOfAJoinAre:
    def test_the_side_the_subjects_the_levels_and_the_states_come_in_that_order(
        self, make_package: MakePackage
    ) -> None:
        edits = (
            same_side((FISHERMAN,), (at("fisherman", "right", "right"),))
            | levels(1, 2)
            | CLOSED
            | NOT_CLOSED
        )
        [join] = continuous_joins(in_play_order(make_package(edits)))

        assert [found.path for found in mismatches_of(join)] == [
            "shots[2].staging.subjects[0].screen",
            "shots[2].tracked[0].level",
            "shots[2].start_state",
        ]

    def test_a_join_that_matches_has_none(self, make_package: MakePackage) -> None:
        [join] = continuous_joins(in_play_order(make_package()))

        assert mismatches_of(join) == []
