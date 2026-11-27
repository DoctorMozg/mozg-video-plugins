"""The round on the set and staging questions of generation-plan 0.19.0, and why it stopped."""

from __future__ import annotations

import json
from typing import Any

from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "set_staging_round.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
FAULTS = [item for item in JUDGED if item["class"] == "fault"]
CONTROLS = [item for item in JUDGED if item["class"] == "control"]
# The fault each row was labelled for, on the two questions the criterion's R counts.
NAMED = ("set_layout", "facing_whom")


def failed(items: list[dict[str, Any]], question: str) -> list[str]:
    return [f"{item['file']} {item['slot']}" for item in items if item.get(question) == "fail"]


def caught() -> list[tuple[str, str]]:
    return [
        (item["file"], item["slot"])
        for item in FAULTS
        for question in NAMED
        if item["expected"].get(question) == "fail" and item.get(question) == "fail"
    ]


class TestTheRound:
    def test_two_judges_answered_each_of_six_sheets(self) -> None:
        sheets = {item["file"] for item in JUDGED}

        assert (len(sheets), len(JUDGED)) == (6, 12)
        assert {item["slot"] for item in JUDGED} == {"j1", "j2"}

    def test_three_of_the_eight_fault_judgements_fail_the_named_question(self) -> None:
        assert caught() == [
            ("s02-gh3-t1", "j1"),
            ("s02-gh3-t1", "j2"),
            ("s07-h3b-t1", "j1"),
        ]

    def test_no_control_judgement_fails_a_new_question(self) -> None:
        questions = ("set_layout", "facing_whom", "eyes_off_lens:The receptionist")

        assert [failed(CONTROLS, question) for question in questions] == [[], [], []]

    def test_both_judges_fail_the_eyes_turned_into_the_lens(self) -> None:
        assert failed(FAULTS, "eyes_off_lens:The receptionist") == [
            "s07-h3b-t1 j1",
            "s07-h3b-t1 j2",
        ]


class TestWhyItStopped:
    def test_an_arc_that_brings_a_window_into_a_wall_it_never_showed_passed_both_judges(
        self,
    ) -> None:
        assert failed(FAULTS, "set_layout") == ["s02-gh3-t1 j1", "s02-gh3-t1 j2"]

    def test_the_stair_seen_through_the_door_of_the_reverse_plate_passed_both_judges(
        self,
    ) -> None:
        plate = [item["set_layout"] for item in FAULTS if item["file"] == "lobby-reverse-night-t2"]

        assert plate == ["pass", "pass"]

    def test_prop_shape_which_neither_round_tested_stays_pending(self) -> None:
        held = {question for each in pending_wordings() for question in each.questions}

        assert "prop_shape" in held
