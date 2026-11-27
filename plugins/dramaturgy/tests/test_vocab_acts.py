"""SCR-034: the acts of the beats are all named or none, count up from the first, none left out."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.rules import Override, RuleRegistry, Tier
from dramakit.subject import Unavailable
from issue_docs import one, paths
from plan_docs import Edits, acted
from stage_docs import WriteCut, check_at
from stage_docs import write_cut as write_cut  # the fixture
from vocab_docs import MakeSubject, found

CHECK = "vocab.beat_acts"
NO_ACT = "no beat of the script map names an act"
# The first beat of the list happens last, so the order in time is the reverse of the list.
LAST_ONE_FIRST: Edits = {
    "script.beats[0].start_s": 4,
    "script.beats[0].end_s": 8,
    "script.beats[1].start_s": 0,
    "script.beats[1].end_s": 4,
}


def at(position: int) -> str:
    return f"script.beats[{position}].act"


class TestActsThatHold:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_an_example_that_names_no_act_is_skipped_not_passed(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        with pytest.raises(Unavailable, match=NO_ACT):
            found(CHECK, make_subject(base=base))

    def test_a_script_map_without_beats_names_no_act_either(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_ACT):
            found(CHECK, make_subject({"script.beats": []}))

    @pytest.mark.parametrize(
        "acts",
        [
            pytest.param((1,), id="one beat in the first act"),
            pytest.param((1, 1, 1), id="one act throughout"),
            pytest.param((1, 1, 2, 2, 3), id="acts that stay and then rise by one"),
            pytest.param((1, 2, 3, 4, 5, 6), id="a new act in every beat"),
        ],
    )
    def test_acts_that_count_up_from_the_first_without_a_gap_pass(
        self, make_subject: MakeSubject, acts: tuple[int, ...]
    ) -> None:
        assert found(CHECK, make_subject(acted(*acts))) == []


class TestAllOrNone:
    def test_a_beat_with_no_act_among_beats_that_have_one_is_flagged_at_its_act(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(CHECK, make_subject(acted(1, None, 2)))) == [at(1)]

    def test_the_finding_names_the_beat_and_counts_those_that_name_an_act(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(1, None, 2))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' names no act, though other beats do.",
            f"{at(1)} is not set, and 2 of 3 beats name an act",
            FixKind.CREATIVE,
            "Name the act of every beat, or of none.",
        )

    def test_every_beat_without_an_act_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(CHECK, make_subject(acted(None, 1, None, None)))) == [
            at(0),
            at(2),
            at(3),
        ]

    def test_the_order_of_the_acts_is_left_alone_until_every_beat_has_one(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(found(CHECK, make_subject(acted(3, None, 1)))) == [at(1)]


class TestTheFirstAct:
    @pytest.mark.parametrize("first", [0, 2, 5])
    def test_a_story_that_opens_in_another_act_than_the_first_is_flagged_at_that_beat(
        self, make_subject: MakeSubject, first: int
    ) -> None:
        assert paths(found(CHECK, make_subject(acted(first, first)))) == [at(0)]

    def test_the_finding_names_the_beat_its_act_and_the_second_it_starts_at(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(2, 2, 3))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "The first beat 'b1' is in act 2, and the story begins in act 1.",
            f"{at(0)} is 2, and it is the beat that starts first, at 0 s",
            FixKind.CREATIVE,
            "Number the acts from 1, so that the beat that opens the story is in act 1.",
        )


class TestTheStepFromBeatToBeat:
    def test_an_act_that_goes_back_is_flagged_at_the_beat_that_goes_back(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(1, 2, 1))))

        assert (issue.path, issue.message, issue.quote) == (
            at(2),
            "Beat 'b3' is in act 1, after beat 'b2' in act 2; the acts do not go back.",
            f"{at(2)} is 1, and {at(1)}, the beat before it in time, is 2",
        )

    def test_the_fix_for_a_step_back_asks_for_acts_that_stay_or_go_up_by_one(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(1, 2, 1))))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give each beat the act it belongs to, so that from one beat to the next the act "
            "stays or goes up by one.",
        )

    @pytest.mark.parametrize(("acts", "missing"), [((1, 3), 2), ((1, 1, 4), 2), ((1, 2, 5), 3)])
    def test_an_act_left_out_is_flagged_at_the_beat_that_jumps_over_it(
        self, make_subject: MakeSubject, acts: tuple[int, ...], missing: int
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(*acts))))

        assert (issue.path, f"no beat is in act {missing}." in issue.message) == (
            at(len(acts) - 1),
            True,
        )

    def test_the_finding_for_a_jump_names_both_beats_and_both_acts(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject(acted(1, 3))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' jumps from act 1 to act 3; no beat is in act 2.",
            f"{at(1)} is 3, and {at(0)}, the beat before it in time, is 1",
            FixKind.CREATIVE,
            "Number the acts one after another, with none left out.",
        )

    def test_every_break_of_the_count_is_flagged_once_where_it_happens(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(acted(2, 1, 4, 4, 3))

        assert paths(found(CHECK, subject)) == [at(0), at(1), at(2), at(4)]


class TestTheOrderInTime:
    def test_the_beats_are_taken_as_they_happen_not_as_they_are_listed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(acted(2, 1) | LAST_ONE_FIRST)

        assert found(CHECK, subject) == []

    def test_acts_that_rise_in_the_list_but_not_in_time_are_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(acted(1, 2) | LAST_ONE_FIRST)

        assert paths(found(CHECK, subject)) == [at(1), at(0)]

    def test_beats_that_start_together_keep_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        together = {"script.beats[0].start_s": 0, "script.beats[1].start_s": 0}

        assert found(CHECK, make_subject(acted(1, 2) | together)) == []


class TestWhereTheRuleApplies:
    def test_it_is_a_structural_invariant_of_drama_story_for_every_family(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [rule] = [each for each in shipped_registry.rules if each.id == "SCR-034"]

        assert (rule.tier, rule.override, rule.skill, rule.applies_to) == (
            Tier.STRUCTURAL,
            Override.NEVER,
            "drama-story",
            (),
        )

    def test_an_example_without_acts_is_skipped_not_passed_at_the_story_stage(
        self, write_cut: WriteCut
    ) -> None:
        status, report, _ = check_at(write_cut("story"), "--stage", "story")

        skipped = {each["rule"]: each["reason"] for each in report["skipped"]}
        assert (status, skipped["SCR-034"]) == (0, NO_ACT)

    def test_the_story_stage_refuses_an_act_that_is_left_out(self, write_cut: WriteCut) -> None:
        _, report, _ = check_at(write_cut("story", edits=acted(1, 3)), "--stage", "story")

        [finding] = [each for each in report["findings"] if each["rule"] == "SCR-034"]
        assert (finding["severity"], finding["tier"], finding["path"]) == (
            "error",
            "structural_invariant",
            at(1),
        )
