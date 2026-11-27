"""SHT-024: what a join cannot be judged on, the finding it makes, and the check run."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.ledger_joins import continuous_states
from dramakit.subject import Subject, Unavailable
from issue_docs import one, skipped
from ledger_docs import (
    FISHERMAN,
    Edits,
    at,
    checks_run,
    finding_of,
    level,
    restaged,
    staging,
    tracked,
)
from ledger_join_docs import CLOSED, NO_STATES, NOT_CLOSED, joined, levels, same_side

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

NO_JOIN = "no shot of the package continues another, so no join can be compared"


class TestWhatCannotBeJudged:
    @pytest.fixture
    def bare(self) -> Edits:
        """A package whose continuous shots hold no staging, no level and no state."""
        return restaged(None, None, None, None) | tracked(None, None, None, None) | NO_STATES

    def test_joins_with_nothing_to_set_side_by_side_are_not_judged_clean(
        self, make_subject: MakeSubject, bare: Edits
    ) -> None:
        with pytest.raises(Unavailable, match="no staging, levels or states to compare"):
            continuous_states(make_subject(bare))

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param({"shots[1].staging": staging("a", FISHERMAN)}, id="the earlier shot"),
            pytest.param({"shots[2].staging": staging("a", FISHERMAN)}, id="the later shot"),
        ],
    )
    def test_staging_in_only_one_of_the_shots_is_nothing_to_compare(
        self, make_subject: MakeSubject, bare: Edits, extra: Edits
    ) -> None:
        with pytest.raises(Unavailable, match="no staging, levels or states to compare"):
            continuous_states(make_subject(bare | extra))

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param(
                {"shots[1].staging": staging("a"), "shots[2].staging": staging("a")}, id="staging"
            ),
            pytest.param(
                {
                    "shots[1].tracked": [level("boat", "condition", 1)],
                    "shots[2].tracked": [level("boat", "condition", 1)],
                },
                id="a level",
            ),
            pytest.param(
                {"shots[1].end_state": "He waits.", "shots[2].start_state": "He waits."},
                id="states",
            ),
        ],
    )
    def test_one_kind_of_thing_to_compare_is_enough(
        self, make_subject: MakeSubject, bare: Edits, extra: Edits
    ) -> None:
        assert continuous_states(make_subject(bare | extra)) == []

    def test_a_package_without_a_continuous_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[2].transition": "cut"})

        assert skipped(lambda: continuous_states(subject)) == NO_JOIN

    def test_one_comparable_join_among_others_that_are_not_is_enough(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[3].transition": "continuous",
            "shots[3].staging": None,
            "shots[3].tracked": None,
            "shots[3].start_state": None,
        }

        assert continuous_states(make_subject(edits)) == []

    def test_the_footage_example_has_no_continuous_shot_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: continuous_states(subject)) == NO_JOIN


class TestTheIssue:
    def test_another_camera_side_names_the_shots_and_the_sides(
        self, make_subject: MakeSubject
    ) -> None:
        edits = joined(staging("a", FISHERMAN), staging("b", FISHERMAN))

        issue = one(continuous_states(make_subject(edits)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "'s03' continues 's02', but it is staged on camera side b, and 's02' on side a.",
            "shots[2].staging.camera_side is 'b' and shots[1].staging.camera_side is 'a'; "
            "shots[2].transition is 'continuous'",
            "Stage 's03' on camera side a as 's02' is, or change the transition to a cut.",
        )

    def test_another_place_names_the_subject_and_the_places(
        self, make_subject: MakeSubject
    ) -> None:
        edits = same_side((FISHERMAN,), (at("fisherman", "right", "right"),))

        issue = one(continuous_states(make_subject(edits)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "'s03' continues 's02', but it puts 'fisherman' at the right of the frame, and 's02' "
            "puts 'fisherman' at the left.",
            "shots[2].staging.subjects[0].screen is 'right' and "
            "shots[1].staging.subjects[0].screen is 'left'; shots[2].transition is 'continuous'",
            "Put 'fisherman' at the left of the frame in 's03', or change the transition to a cut.",
        )

    def test_another_facing_names_the_subject_and_the_ways(self, make_subject: MakeSubject) -> None:
        edits = same_side((FISHERMAN,), (at("fisherman", "left", "left"),))

        issue = one(continuous_states(make_subject(edits)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "'s03' continues 's02', but it has 'fisherman' facing left, and 's02' has 'fisherman' "
            "facing right.",
            "shots[2].staging.subjects[0].facing is 'left' and "
            "shots[1].staging.subjects[0].facing is 'right'; shots[2].transition is 'continuous'",
            "Have 'fisherman' face right in 's03', or change the transition to a cut.",
        )

    def test_another_level_names_the_state_the_subject_and_the_levels(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(continuous_states(make_subject(levels(1, 2))))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "'s03' continues 's02', but it shows the 'condition' of 'boat' at level 2, and 's02' "
            "shows it at level 1.",
            "shots[2].tracked[0].level is 2 and shots[1].tracked[0].level is 1; "
            "shots[2].transition is 'continuous'",
            "Show the 'condition' of 'boat' at level 1 in 's03', or change the transition to a "
            "cut.",
        )

    def test_opposed_states_name_the_texts_the_words_and_the_negation(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(continuous_states(make_subject(CLOSED | NOT_CLOSED)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "'s03' continues 's02', but its start state 'The door is not closed.' and the end "
            "state 'The door is closed.' of 's02' use the same words in the same order, but only "
            "the start state carries the negation 'not'.",
            "shots[1].end_state is 'The door is closed.' and shots[2].start_state is 'The door is "
            "not closed.': the words (door, closed) are the same in the same order, and only the "
            "start state has 'not'; shots[2].transition is 'continuous'",
            "Reword the start state of 's03' or the end state of 's02' so that they agree, or "
            "change the transition to a cut.",
        )

    def test_a_negated_end_state_is_named_as_the_one_that_carries_the_negation(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[1].end_state": "The door is never closed.",
            "shots[2].start_state": "The door is closed.",
        }

        issue = one(continuous_states(make_subject(edits)))

        assert "only the end state carries the negation 'never'" in issue.message

    def test_every_fix_is_a_creative_one(self, make_subject: MakeSubject) -> None:
        edits = (
            joined(staging("a", FISHERMAN), staging("b", FISHERMAN))
            | levels(1, 2)
            | CLOSED
            | NOT_CLOSED
        )

        issues = continuous_states(make_subject(edits))

        assert {issue.fix_kind for issue in issues} == {FixKind.CREATIVE}
        assert len(issues) == 3

    def test_a_long_state_is_cut_short_in_the_message_and_the_quote(
        self, make_subject: MakeSubject
    ) -> None:
        long = "the door is closed " + "and the rope is coiled " * 20
        edits = {"shots[1].end_state": long, "shots[2].start_state": "not " + long}

        issue = one(continuous_states(make_subject(edits)))

        assert (len(issue.message) < 300, len(issue.quote) < 400) == (True, True)


class TestInTheCheckRun:
    def test_the_example_runs_the_check_and_finds_nothing(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package()

        assert status == 0
        assert "ledger.continuous_states" in checks_run(report)
        assert report["summary"]["blocking"] == 0

    def test_a_mismatch_at_a_join_is_an_error_that_blocks(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(
            {"shots[2].staging.subjects[0].screen": "right"},
        )

        found = finding_of(report, "SHT-024")
        assert (status, found["severity"], found["path"], report["summary"]["blocking"]) == (
            1,
            "error",
            "shots[2].staging.subjects[0].screen",
            1,
        )

    def test_the_footage_example_does_not_run_the_check(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="kitchen")

        assert "ledger.continuous_states" not in checks_run(report)
