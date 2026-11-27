"""TIM-013: the planned lengths of the shots add up to the runtime of the brief."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_shot_total import shot_total
from issue_docs import one, skipped
from package_docs import Json, MakeSubject

# The harbour example plans four shots of 4 s for a runtime of 16 s; the kitchen one 5, 5, 3 and 2.
SLACK = [
    pytest.param({"brief.runtime_s": 16.5}, id="half a second over the plan"),
    pytest.param({"brief.runtime_s": 15.5}, id="half a second under the plan"),
    pytest.param({"brief.runtime_s": 16.999}, id="just under a second over"),
    pytest.param({"brief.runtime_s": 15.001}, id="just under a second under"),
]
OFF = [
    pytest.param({"brief.runtime_s": 17}, 16, "17", id="a second over the plan"),
    pytest.param({"brief.runtime_s": 15}, 16, "15", id="a second under the plan"),
    pytest.param({"brief.runtime_s": 60}, 16, "60", id="a minute for a short plan"),
    pytest.param({"shots[0].planned_s": 9}, 21, "16", id="a long shot in the plan"),
    pytest.param({"brief.runtime_s": 16.5, "shots[0].planned_s": 2}, 14, "16.5", id="a fraction"),
]


class TestTheShotsAgainstTheRuntime:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_add_up(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert shot_total(make_subject(base=base)) == []

    @pytest.mark.parametrize("edits", SLACK)
    def test_less_than_a_second_of_difference_is_let_by(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert shot_total(make_subject(edits)) == []

    @pytest.mark.parametrize(("edits", "planned", "runtime"), OFF)
    def test_a_second_or_more_of_difference_is_a_finding_at_the_runtime(
        self, make_subject: MakeSubject, edits: Json, planned: int, runtime: str
    ) -> None:
        issue = one(shot_total(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "brief.runtime_s",
            f"The planned lengths of the 4 shots add up to {planned} s, "
            f"but the brief gives a runtime of {runtime} s.",
        )

    def test_the_quote_gives_both_numbers_and_the_slack(self, make_subject: MakeSubject) -> None:
        issue = one(shot_total(make_subject({"brief.runtime_s": 20})))

        assert issue.quote == (
            "brief.runtime_s is 20; the planned_s of shots[] add up to 16, "
            "and they may differ from the runtime by less than 1 s"
        )

    def test_the_fix_leaves_it_to_the_writer_which_side_to_move(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_total(make_subject({"brief.runtime_s": 20})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Plan the shots to add up to 20 s, or set the runtime to 16 s.",
        )

    def test_a_single_shot_is_counted_in_the_singular(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots": lambda old: old[:1]})

        assert one(shot_total(subject)).message.startswith(
            "The planned lengths of the 1 shot add up"
        )

    def test_the_kitchen_example_with_a_longer_shot_adds_up_to_more(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shot_total(make_subject({"shots[3].planned_s": 4}, base="kitchen")))

        assert "add up to 17 s, but the brief gives a runtime of 15 s" in issue.message

    def test_the_word_count_of_the_script_is_not_this_rules(
        self, make_subject: MakeSubject
    ) -> None:
        assert shot_total(make_subject({"script.words": 3})) == []


class TestAPackageWithNoShots:
    @pytest.mark.parametrize("edits", [BARE, {"shots": []}], ids=["a bare package", "no shots"])
    def test_the_lengths_of_no_shots_are_not_added_up_and_the_check_is_skipped(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        reason = skipped(lambda: shot_total(make_subject(edits)))

        assert reason == "the package lists no shot to add up"
