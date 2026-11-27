"""The answers of the first calibration round, replayed offline against the decision table.

The judges' answers are recorded; the questions are built again from each request's `shows`, so a
change to the size pairs or to the decision shows up here. The model itself is not tested.
"""

from __future__ import annotations

from typing import Any, cast

import pytest
from fal_judge_calibration import Round
from fal_judge_docs import everything_passes
from falkit.judge_answer import check_answer
from falkit.ledger_cli_write import Refusal

FIRST = Round("first_round")
JUDGED = FIRST.judged
PAIR = "scale:Tall mirror shard/Wooden bat"
judged = FIRST.item
sheet_for = FIRST.sheet_for
document_for = FIRST.document_for
answer_of = FIRST.answer_of
decision_of = FIRST.decision_of


@pytest.mark.parametrize("item", JUDGED, ids=[item["file"] for item in JUDGED])
class TestEachJudgedFile:
    def test_the_decision_is_the_one_expected_after_the_fixes(self, item: dict[str, Any]) -> None:
        _, answer = answer_of(item)

        assert decision_of(item, answer) == item["expect"]

    def test_the_heaviest_fault_is_as_heavy_as_expected(self, item: dict[str, Any]) -> None:
        _, answer = answer_of(item)

        severities = {entry.severity for entry in answer.acting}
        heaviest = next((each for each in ("critical", "major") if each in severities), None)
        assert heaviest == item.get("worst")


class TestTheKnownMiss:
    def test_only_the_standing_shard_is_a_miss(self) -> None:
        assert [item["file"] for item in JUDGED if item.get("known_miss")] == ["ff-chorus3-shard"]

    def test_a_person_would_have_flagged_what_the_judge_passed(self) -> None:
        item = judged("ff-chorus3-shard")
        _, answer = answer_of(item)

        assert decision_of(item, answer) == item["expect"] == "pass"
        assert item["human"] == "flag"

    def test_every_other_decision_is_what_a_person_would_say(self) -> None:
        assert all(
            item.get("human", item["expect"]) == item["expect"]
            for item in JUDGED
            if not item.get("known_miss")
        )


class TestTheSizePairRule:
    @pytest.mark.parametrize("label", ["s43", "s44"])
    def test_props_beside_a_person_are_not_also_set_against_each_other(self, label: str) -> None:
        sheet = sheet_for(judged(label)["request"])

        assert PAIR not in {question.key for question in sheet.questions}
        assert {q.key for q in sheet.questions if q.scale} == {
            "scale:Wooden bat/The singer",
            "scale:Tall mirror shard/The singer",
        }

    @pytest.mark.parametrize("label", ["s47", "s49"])
    def test_props_with_nobody_to_measure_against_are_set_against_each_other(
        self, label: str
    ) -> None:
        sheet = sheet_for(judged(label)["request"])

        assert [q.key for q in sheet.questions if q.scale] == [PAIR]

    def test_the_answer_to_the_dropped_pair_was_recorded_and_is_no_longer_read(self) -> None:
        item = judged("s43")
        sheet, answer = answer_of(item)

        assert PAIR in item["answers"]
        assert item["answers"][PAIR]["observed_ratio"] == 1.35
        assert PAIR not in {entry.question.key for entry in answer.entries}
        assert len(answer.entries) == len(sheet.questions)

    def test_the_take_with_two_major_sizes_is_flagged_for_them_alone(self) -> None:
        _, answer = answer_of(judged("s43"))

        assert {entry.question.key for entry in answer.acting} == {
            "scale:Wooden bat/The singer",
            "scale:Tall mirror shard/The singer",
        }
        assert all(entry.severity == "major" for entry in answer.acting)

    def test_the_prop_pair_alone_still_flags_a_take_without_people(self) -> None:
        _, answer = answer_of(judged("s49"))

        [entry] = answer.acting
        assert (entry.question.key, entry.severity) == (PAIR, "critical")


class TestTheSheetCodeBindsTheRequest:
    @pytest.mark.parametrize(("one", "other"), [("s43", "s44"), ("s47", "s49")])
    def test_requests_that_ask_the_same_questions_have_different_codes(
        self, one: str, other: str
    ) -> None:
        first, second = sheet_for(one), sheet_for(other)

        assert [q.key for q in first.questions] == [q.key for q in second.questions]
        assert first.fingerprint != second.fingerprint

    def test_the_answer_written_for_one_is_refused_for_the_other(self) -> None:
        first, second = sheet_for("s47"), sheet_for("s49")
        document = document_for(first, judged("s47")) | {"sheet": first.fingerprint}

        with pytest.raises(Refusal, match="the answer is for sheet"):
            check_answer(second, document, fixable=False)


class TestThePlaceAnswerCarriesEvidence:
    def test_the_recorded_pass_without_what_was_seen_is_refused(self) -> None:
        item = judged("s47")
        sheet = sheet_for(item["request"])
        document = everything_passes(sheet)
        answers = cast("dict[str, Any]", document["answers"])
        for question in sheet.questions:
            if question.key in item["answers"]:
                answers[question.id] = dict(item["answers"][question.key])

        with pytest.raises(Refusal, match="wants it for a pass too"):
            check_answer(sheet, document, fixable=False)
