"""SHT-025: a tracked state never falls from one shot to the next, in the order the shots play."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.ledger_levels import state_monotonic
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from ledger_docs import Edits, Json, checks_run, finding_of, level, levels_of, rules_found, tracked

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]


def boat(*values: int | None) -> Edits:
    return levels_of("boat", "condition", *values)


def at(*positions: int) -> list[str]:
    return [f"shots[{position}].tracked[0].level" for position in positions]


def mood(*values: int | None) -> Edits:
    """The fisherman's mood, a state of one scene by its name: s01 and s02 play in sc1, s03 and
    s04 in sc2.
    """
    return levels_of("fisherman", "mood", *values)


def scoped(state: str, value: int, scope: str) -> list[Json]:
    return [{**level("fisherman", state, value), "scope": scope}]


class TestWhatHolds:
    @pytest.mark.parametrize(
        "values",
        [
            pytest.param((0, 0, 0, 0), id="untouched throughout"),
            pytest.param((0, 1, 2, 3), id="rising by one"),
            pytest.param((0, 0, 1, 1), id="rising and held"),
            pytest.param((2, 2, 3, 3), id="starting above zero"),
            pytest.param((0, 2, 2, 5), id="rising by more than one"),
            pytest.param((0, None, 1, None), id="shots between that do not track it"),
            pytest.param((None, None, None, 4), id="a single shot"),
            pytest.param((None, 1, None, 1), id="held across a shot that does not track it"),
        ],
    )
    def test_levels_that_stay_or_rise_hold(
        self, make_subject: MakeSubject, values: tuple[int | None, ...]
    ) -> None:
        assert state_monotonic(make_subject(boat(*values))) == []

    def test_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert state_monotonic(make_subject()) == []

    def test_states_of_other_subjects_and_other_names_are_followed_apart(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "condition", 3), level("fisherman", "health", 0)],
            [level("boat", "integrity", 0), level("fisherman", "health", 2)],
            [level("boat", "condition", 3), level("fisherman", "health", 2)],
            None,
        )

        assert state_monotonic(make_subject(edits)) == []

    def test_two_subjects_with_a_state_of_one_name_are_followed_apart(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "condition", 3), level("crate", "condition", 0)],
            [level("boat", "condition", 3), level("crate", "condition", 1)],
            None,
            None,
        )

        assert state_monotonic(make_subject(edits)) == []

    def test_a_name_written_in_other_case_or_spacing_is_the_same_state(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "Structural  Integrity", 2)],
            [level("boat", " structural integrity", 1)],
            None,
            None,
        )

        assert paths(state_monotonic(make_subject(edits))) == at(1)


class TestWhatFalls:
    @pytest.mark.parametrize(
        ("values", "found"),
        [
            pytest.param((0, 2, 1, 1), at(2), id="a fall is flagged at the shot it shows in"),
            pytest.param((3, 1, 0, 0), at(1, 2), id="two falls in a row"),
            pytest.param((0, 3, 1, 2), at(2), id="a rise after a fall is not a fall"),
            pytest.param((2, None, None, 1), at(3), id="a fall across shots that do not track it"),
            pytest.param((1, 0, 0, 0), at(1), id="down to zero"),
            pytest.param((5, 4, 5, 4), at(1, 3), id="a fall after every rise"),
        ],
    )
    def test_a_level_below_the_one_before_it_is_flagged(
        self, make_subject: MakeSubject, values: tuple[int | None, ...], found: list[str]
    ) -> None:
        assert paths(state_monotonic(make_subject(boat(*values)))) == found

    def test_a_fall_is_judged_against_the_shot_before_not_the_highest_level_so_far(
        self, make_subject: MakeSubject
    ) -> None:
        assert len(state_monotonic(make_subject(boat(0, 4, 2, 3)))) == 1

    def test_each_state_is_judged_on_its_own(self, make_subject: MakeSubject) -> None:
        edits = tracked(
            [level("boat", "condition", 3), level("fisherman", "health", 0)],
            [level("boat", "condition", 3), level("fisherman", "health", 2)],
            [level("boat", "condition", 1), level("fisherman", "health", 1)],
            None,
        )

        assert paths(state_monotonic(make_subject(edits))) == [
            "shots[2].tracked[0].level",
            "shots[2].tracked[1].level",
        ]

    def test_two_levels_of_one_state_in_one_shot_are_judged_in_the_order_listed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "condition", 2), level("boat", "condition", 1)], None, None, None
        )

        assert paths(state_monotonic(make_subject(edits))) == ["shots[0].tracked[1].level"]

    def test_the_shots_are_followed_in_the_order_they_play(self, make_subject: MakeSubject) -> None:
        edits = boat(0, 1, 2, 3) | {"shots[1].order": 3, "shots[2].order": 2}

        assert paths(state_monotonic(make_subject(edits))) == at(1)


class TestTheScopeOfAState:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(mood(2, None, None, 0), id="named as a state of one scene"),
            pytest.param(
                tracked(
                    scoped("condition", 2, "scene"), None, None, scoped("condition", 0, "scene")
                ),
                id="given the scope scene",
            ),
            pytest.param(mood(3, 3, 1, 1), id="lower from the first shot of the next scene on"),
            pytest.param(
                tracked(scoped("mood", 2, "film"), None, None, scoped("mood", 0, "scene")),
                id="the later entry's scope decides",
            ),
        ],
    )
    def test_a_state_of_one_scene_starts_again_in_the_next(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        assert state_monotonic(make_subject(edits)) == []

    @pytest.mark.parametrize(
        ("edits", "found"),
        [
            pytest.param(mood(2, 1, None, None), at(1), id="within the first scene"),
            pytest.param(mood(3, None, 2, 1), at(3), id="within the next scene"),
            pytest.param(mood(3, 2, 2, 1), at(1, 3), id="within each scene"),
            pytest.param(
                tracked(scoped("mood", 2, "film"), None, None, scoped("mood", 0, "film")),
                at(3),
                id="a state of one scene by its name given the scope film",
            ),
            pytest.param(
                tracked(scoped("mood", 2, "scene"), None, None, scoped("mood", 0, "film")),
                at(3),
                id="a later entry that holds for the film",
            ),
            pytest.param(boat(2, None, None, 1), at(3), id="a state of no kind holds for the film"),
            pytest.param(
                levels_of("fisherman", "wet wound", 2, None, None, 0),
                at(3),
                id="a name of a passing kind and of a wound",
            ),
        ],
    )
    def test_a_state_still_never_falls_within_its_scope(
        self, make_subject: MakeSubject, edits: Edits, found: list[str]
    ) -> None:
        assert paths(state_monotonic(make_subject(edits))) == found

    def test_a_fall_of_a_state_of_one_scene_names_its_scene(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(state_monotonic(make_subject(mood(2, 1, None, None))))

        assert (issue.message, issue.quote) == (
            "The 'mood' of 'fisherman' falls from level 2 in 's01' to level 1 in 's02', and a "
            "tracked state never falls within its scene.",
            "shots[1].tracked[0].level is 1 and shots[0].tracked[0].level is 2 for the same "
            "state, which must not fall in play order within the scene",
        )

    def test_a_state_that_starts_again_is_logged_with_both_scenes(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dramakit.ledger_levels"):
            state_monotonic(make_subject(mood(2, None, None, 0)))

        assert (
            "the 'mood' of 'fisherman' starts again in 'sc2': a state of one scene, last seen in "
            "'sc1'" in caplog.messages
        )


class TestTheIssue:
    def test_it_names_the_state_the_levels_and_the_shots(self, make_subject: MakeSubject) -> None:
        issue = one(state_monotonic(make_subject(boat(0, 2, 1, 1))))

        assert (issue.message, issue.quote) == (
            "The 'condition' of 'boat' falls from level 2 in 's02' to level 1 in 's03', and a "
            "tracked state never falls.",
            "shots[2].tracked[0].level is 1 and shots[1].tracked[0].level is 2 for the same "
            "state, which must not fall in play order",
        )

    def test_the_fix_is_a_creative_one_that_offers_both_ways(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(state_monotonic(make_subject(boat(0, 2, 1, 1))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give the 'condition' of 'boat' at least level 2 in 's03', or a lower level in 's02' "
            "if that one was set too high.",
        )

    def test_the_place_of_the_entry_in_its_shot_is_named(self, make_subject: MakeSubject) -> None:
        edits = tracked(
            [level("fisherman", "health", 0), level("boat", "condition", 2)],
            [level("fisherman", "health", 0), level("boat", "condition", 1)],
            None,
            None,
        )

        issue = one(state_monotonic(make_subject(edits)))

        assert issue.quote.startswith(
            "shots[1].tracked[1].level is 1 and shots[0].tracked[1].level"
        )

    def test_each_shot_names_the_place_where_it_lists_the_state(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "condition", 2)],
            [level("fisherman", "health", 0), level("boat", "condition", 1)],
            None,
            None,
        )

        issue = one(state_monotonic(make_subject(edits)))

        assert (issue.path, issue.quote.split(" for ")[0]) == (
            "shots[1].tracked[1].level",
            "shots[1].tracked[1].level is 1 and shots[0].tracked[0].level is 2",
        )

    def test_the_state_is_spelled_as_the_later_shot_spells_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            [level("boat", "Condition", 2)], [level("boat", "condition", 1)], None, None
        )

        issue = one(state_monotonic(make_subject(edits)))

        assert issue.message.startswith("The 'condition' of 'boat' falls")

    def test_the_later_shot_is_named_by_its_id_not_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = boat(0, 1, 2, 3) | {"shots[1].order": 3, "shots[2].order": 2}

        issue = one(state_monotonic(make_subject(edits)))

        assert "falls from level 2 in 's03' to level 1 in 's02'" in issue.message


class TestWhatCannotBeJudged:
    def test_a_package_where_no_shot_tracks_a_state_is_not_judged_clean(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package tracks a state"):
            state_monotonic(make_subject(boat()))

    def test_a_footage_package_is_not_judged_clean(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="no shot of the package tracks a state"):
            state_monotonic(make_subject(base="kitchen"))


class TestInTheCheckRun:
    def test_the_example_runs_the_check_and_finds_nothing(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package()

        assert status == 0
        assert "ledger.state_monotonic" in checks_run(report)
        assert report["summary"]["blocking"] == 0

    def test_a_state_of_one_scene_is_still_held_at_a_continuous_joint_across_scenes(
        self, check_package: CheckPackage
    ) -> None:
        # s03 continues s02 across the cut into sc2: SHT-024 compares the levels whatever the scope.
        _, report, _ = check_package(mood(None, 2, 0, None))

        assert ("SHT-024" in rules_found(report), "SHT-025" in rules_found(report)) == (True, False)

    def test_a_fall_is_an_error_that_blocks(self, check_package: CheckPackage) -> None:
        # The fall is at a cut: at the continuous join of the example SHT-024 would flag it too.
        status, report, _ = check_package(boat(0, 2, 2, 1))

        found = finding_of(report, "SHT-025")
        assert (status, found["severity"], found["path"], report["summary"]["blocking"]) == (
            1,
            "error",
            "shots[3].tracked[0].level",
            1,
        )
