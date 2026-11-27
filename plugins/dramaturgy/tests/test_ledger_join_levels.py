"""SHT-024: a join keeps the levels of the tracked states and the states the shots tell."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.ledger_joins import continuous_states
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from ledger_docs import Edits, level, tracked
from ledger_join_docs import CLOSED, NOT_CLOSED, levels

MakeSubject = Callable[..., Subject]


class TestTheLevels:
    @pytest.mark.parametrize("value", [0, 1, 5])
    def test_the_same_level_holds(self, make_subject: MakeSubject, value: int) -> None:
        assert continuous_states(make_subject(levels(value, value))) == []

    @pytest.mark.parametrize(("before", "after"), [(1, 2), (2, 1), (0, 3), (3, 0)])
    def test_another_level_is_flagged_whether_it_rises_or_falls(
        self, make_subject: MakeSubject, before: int, after: int
    ) -> None:
        issues = continuous_states(make_subject(levels(before, after)))

        assert paths(issues) == ["shots[2].tracked[0].level"]

    @pytest.mark.parametrize("edits", [levels(None, 2), levels(2, None), levels(None, None)])
    def test_a_state_that_only_one_of_the_shots_gives_is_left_out(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        assert continuous_states(make_subject(edits)) == []

    def test_a_state_of_another_subject_or_name_is_a_state_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            None,
            [level("boat", "condition", 1), level("fisherman", "health", 0)],
            [level("boat", "integrity", 3), level("crate", "condition", 4)],
            None,
        )

        assert continuous_states(make_subject(edits)) == []

    def test_the_name_of_a_state_is_taken_in_any_case_and_spacing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            None,
            [level("boat", "Structural  Integrity", 1)],
            [level("boat", " structural integrity", 2)],
            None,
        )

        assert paths(continuous_states(make_subject(edits))) == ["shots[2].tracked[0].level"]

    def test_the_paths_name_the_place_of_the_entry_in_the_later_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            None,
            [level("boat", "condition", 1)],
            [level("fisherman", "health", 0), level("boat", "condition", 2)],
            None,
        )

        issue = one(continuous_states(make_subject(edits)))

        assert issue.path == "shots[2].tracked[1].level"
        assert issue.quote.startswith(
            "shots[2].tracked[1].level is 2 and shots[1].tracked[0].level is 1"
        )

    def test_the_quote_names_the_place_where_the_earlier_shot_lists_the_state(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            None,
            [level("fisherman", "health", 0), level("boat", "condition", 1)],
            [level("boat", "condition", 2)],
            None,
        )

        issue = one(continuous_states(make_subject(edits)))

        assert issue.quote.startswith(
            "shots[2].tracked[0].level is 2 and shots[1].tracked[1].level is 1;"
        )

    def test_a_state_listed_twice_in_the_earlier_shot_counts_where_it_is_first_listed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = tracked(
            None,
            [level("boat", "condition", 1), level("boat", "condition", 4)],
            [level("boat", "condition", 1)],
            None,
        )

        assert continuous_states(make_subject(edits)) == []

    def test_each_entry_of_the_later_shot_is_judged(self, make_subject: MakeSubject) -> None:
        edits = tracked(
            None,
            [level("boat", "condition", 1), level("fisherman", "health", 1)],
            [level("boat", "condition", 2), level("fisherman", "health", 0)],
            None,
        )

        assert paths(continuous_states(make_subject(edits))) == [
            "shots[2].tracked[0].level",
            "shots[2].tracked[1].level",
        ]


class TestTheStates:
    def test_an_end_state_and_a_start_state_that_say_the_opposite_are_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        issues = continuous_states(make_subject(CLOSED | NOT_CLOSED))

        assert paths(issues) == ["shots[2].start_state"]

    def test_a_negated_end_state_is_flagged_as_well(self, make_subject: MakeSubject) -> None:
        edits = {
            "shots[1].end_state": "The door is not closed.",
            "shots[2].start_state": "The door is closed.",
        }

        assert paths(continuous_states(make_subject(edits))) == ["shots[2].start_state"]

    @pytest.mark.parametrize(
        ("end", "start"),
        [
            pytest.param("The door is closed.", "The door is closed.", id="the same"),
            pytest.param("The door is closed.", "The door is shut.", id="other words"),
            pytest.param("The door is not closed.", "The door is never closed.", id="both negated"),
            pytest.param("The door is closed.", "The door is not fully closed.", id="a word more"),
            pytest.param(None, "The door is not closed.", id="no end state"),
            pytest.param("The door is closed.", None, id="no start state"),
            pytest.param("", "The door is not closed.", id="a blank end state"),
            pytest.param("The door is closed.", "  ", id="a blank start state"),
        ],
    )
    def test_states_that_do_not_say_the_opposite_hold(
        self, make_subject: MakeSubject, end: str | None, start: str | None
    ) -> None:
        edits = {"shots[1].end_state": end, "shots[2].start_state": start}

        assert continuous_states(make_subject(edits)) == []

    def test_a_cut_may_start_from_another_state_and_leaves_no_join_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        edits = CLOSED | NOT_CLOSED | {"shots[2].transition": "cut"}

        reason = skipped(lambda: continuous_states(make_subject(edits)))

        assert reason == "no shot of the package continues another, so no join can be compared"

    def test_the_end_state_that_counts_is_the_one_of_the_shot_continued(
        self, make_subject: MakeSubject
    ) -> None:
        edits = CLOSED | NOT_CLOSED | {"shots[2].continuity_from": "s01"}

        assert continuous_states(make_subject(edits)) == []
