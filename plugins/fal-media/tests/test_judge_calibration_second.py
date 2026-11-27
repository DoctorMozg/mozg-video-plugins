"""The answers of the second calibration round, replayed offline against the decision table.

The round ran after the first round's fixes. Its two answers about the s37 take predate the
wording on a second lamp and on what a reference already shows, so that take is a known false flag.
Every take with a critical fault is now drawn again where it was only flagged in 0.8.0.
"""

from __future__ import annotations

from typing import Any

import pytest
from fal_judge_calibration import Round

SECOND = Round("second_round")
JUDGED = SECOND.judged
EXPECTED = {
    "fix": ["ff-chorus3-shard"],
    "redraw": ["s44", "s47", "s49", "s37-rejected", "s43", "s37"],
    "pass": ["ff-s06", "ff-chorus1", "s06"],
}


@pytest.mark.parametrize("item", JUDGED, ids=[item["file"] for item in JUDGED])
class TestEachJudgedFile:
    def test_the_decision_is_the_one_expected(self, item: dict[str, Any]) -> None:
        _, answer = SECOND.answer_of(item)

        assert SECOND.decision_of(item, answer) == item["expect"]

    def test_the_heaviest_fault_is_as_heavy_as_expected(self, item: dict[str, Any]) -> None:
        _, answer = SECOND.answer_of(item)

        severities = {entry.severity for entry in answer.acting}
        heaviest = next((each for each in ("critical", "major") if each in severities), None)
        assert heaviest == item.get("worst")


class TestTheTable:
    def test_each_decision_holds_the_files_that_were_decided(self) -> None:
        found = {
            decision: [item["file"] for item in JUDGED if item["expect"] == decision]
            for decision in EXPECTED
        }
        assert {key: sorted(value) for key, value in found.items()} == {
            key: sorted(value) for key, value in EXPECTED.items()
        }

    def test_every_fault_of_the_first_round_that_a_person_found_is_caught(self) -> None:
        # The standing shard passed in the first round; now its support is the fault that is fixed.
        item = SECOND.item("ff-chorus3-shard")
        _, answer = SECOND.answer_of(item)

        assert [entry.question.key for entry in answer.acting] == ["support"]
        assert SECOND.decision_of(item, answer) == "fix"


class TestTheKnownFalseFlag:
    def test_only_the_take_with_the_lamp_and_the_skyline_is_a_false_flag(self) -> None:
        assert [item["file"] for item in JUDGED if item.get("known_false_flag")] == ["s37"]

    def test_a_person_would_have_passed_what_the_judge_flagged(self) -> None:
        item = SECOND.item("s37")
        _, answer = SECOND.answer_of(item)

        assert SECOND.decision_of(item, answer) == item["expect"] == "redraw"
        assert item["human"] == "pass"

    def test_the_flag_rests_on_a_second_lamp_counted_as_a_duplicate(self) -> None:
        _, answer = SECOND.answer_of(SECOND.item("s37"))

        assert {entry.question.key for entry in answer.acting} == {"duplicate", "location"}

    def test_both_answers_of_the_take_say_that_they_predate_the_new_wording(self) -> None:
        notes = {item["file"]: item["note"] for item in JUDGED if "note" in item}

        assert sorted(notes) == ["s37", "s37-rejected"]
        assert all("Recorded before the wording" in note for note in notes.values())

    def test_every_other_decision_is_what_a_person_would_say(self) -> None:
        assert all(
            item.get("human", item["expect"]) == item["expect"]
            for item in JUDGED
            if not item.get("known_false_flag")
        )


class TestTheFaceQuestions:
    def test_a_person_with_references_is_asked_for_a_face_against_each_picture(self) -> None:
        sheet = SECOND.sheet_for("s06")

        asked = {question.key: question for question in sheet.questions}
        assert "face_unlike:The singer" in asked
        assert "face_unlike:The stranger" in asked

    def test_the_recorded_face_answers_are_unverified_and_do_not_act(self) -> None:
        item = SECOND.item("ff-s06")
        _, answer = SECOND.answer_of(item)

        unverified = {entry.question.key for entry in answer.unverified}
        assert {"face_unlike:The singer", "face_unlike:The stranger"} <= unverified
        assert answer.acting == ()
