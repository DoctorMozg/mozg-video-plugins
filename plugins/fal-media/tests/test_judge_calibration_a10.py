"""Takes a reviewer found faulty at the review of a cut, after each had passed, replayed offline.

Each names the questions that catch its fault; the catch rate is reported beside the held-out tally.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest
from fal_judge_calibration import (
    A10Round,
    MotionRound,
    catches,
    decisions_agree,
    questions_agree,
    unless_pending,
)

A10 = A10Round()
MOTION = MotionRound()
JUDGED = A10.judged
FIRST_JUDGES = [item for item in JUDGED if "repeat_of" not in item]


@pytest.mark.parametrize("item", JUDGED, ids=[item["file"] for item in JUDGED])
class TestEachTakeOfTheReview:
    def test_the_replayed_decision_is_the_recorded_one(self, item: dict[str, Any]) -> None:
        _, answer = unless_pending(lambda: A10.answer_of(item))

        assert A10.decision_of(item, answer) == item["decision"]

    def test_it_was_labelled_as_rejected(self, item: dict[str, Any]) -> None:
        assert (item["labeller"], item["class"]) == ("owner", "rejected")

    def test_it_names_the_questions_that_catch_its_fault(self, item: dict[str, Any]) -> None:
        assert item["caught_by"]
        assert all(isinstance(key, str) and key for key in item["caught_by"])


class TestTheCatchRate:
    def test_the_review_holds_thirteen_takes(self) -> None:
        assert len(A10.named(MOTION)) == 13

    def test_today_the_named_fault_is_caught_in_three_takes_of_thirteen(self) -> None:
        # i05 and i10 are missed and so are the mirror takes; the colour question caught s22, and a
        # first judge alone decides the count.
        caught = unless_pending(lambda: A10.caught(MOTION))

        assert caught == ["s12-a10", "s16-a10", "s22-a10"]

    def test_both_judges_of_s22_fail_the_colour_question_under_the_narrower_wording(self) -> None:
        results = {
            label: A10.item(label)["answers"]["colour_holds"]["result"]
            for label in ("s22-a10", "s22-a10-j2")
        }

        assert results == {"s22-a10": "fail", "s22-a10-j2": "fail"}

    def test_a_failed_question_that_names_another_fault_catches_nothing(self) -> None:
        # The figure vanishes as the glass bursts: a redraw, but not for the missing contact.
        item = A10.item("s14-a10")
        _, answer = unless_pending(lambda: A10.answer_of(item))

        assert A10.decision_of(item, answer) == "redraw"
        assert not catches(answer, item["caught_by"])

    def test_a_question_the_judge_failed_catches_the_fault_it_names(self) -> None:
        _, answer = unless_pending(lambda: A10.answer_of(A10.item("s14-a10")))

        assert catches(answer, ["person_pops"])

    @pytest.mark.parametrize("label", ["s35-r30", "s37-r30", "i18-r30", "s39-r33"])
    def test_the_motion_round_takes_of_the_review_carry_its_relabel(self, label: str) -> None:
        assert label in A10.also
        assert "relabelled" in MOTION.item(label)


class TestTheTwoJudgesOfAHeldOutTake:
    def test_the_four_held_out_takes_were_decided_alike_by_three_of_their_pairs(self) -> None:
        assert decisions_agree(JUDGED) == (3, 4)

    def test_the_two_judges_shared_129_of_137_question_results(self) -> None:
        assert questions_agree(JUDGED) == (129, 137)


class TestTheSplit:
    def test_the_takes_are_split_by_the_hash_of_their_names(self) -> None:
        halves = {item["file"]: item["half"] for item in FIRST_JUDGES}

        assert halves == {
            "i05-a10": "tuning",
            "i10-a10": "tuning",
            "s06-a10": "tuning",
            "s12-a10": "held_out",
            "s14-a10": "held_out",
            "s16-a10": "tuning",
            "s18-a10": "held_out",
            "s22-a10": "held_out",
            "s28-a10": "tuning",
        }

    def test_the_halves_differ_by_one_take(self) -> None:
        assert Counter(item["half"] for item in FIRST_JUDGES) == {"tuning": 5, "held_out": 4}

    def test_no_take_of_the_review_is_also_a_record_of_the_motion_round(self) -> None:
        shots = {item["request"]["id"] for item in MOTION.judged}

        assert shots.isdisjoint(item["request"]["id"] for item in JUDGED)
