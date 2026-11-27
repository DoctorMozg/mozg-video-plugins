"""The second round on set_layout and facing_whom, whose criterion held on fresh takes."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "set_staging_round_2.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
# The criterion counts only these two; the eye and prop answers are recorded beside them.
NAMED = ("set_layout", "facing_whom")


def half(name: str) -> list[dict[str, Any]]:
    return [item for item in JUDGED if item["half"] == name]


def judgements(items: list[dict[str, Any]], label: str) -> list[str]:
    """Each named answer on a row labelled `label`, as the judge gave it."""
    return [
        item[question]
        for item in items
        for question in NAMED
        if item["expected"].get(question) == label
    ]


def fault_rows_no_judge_failed(items: list[dict[str, Any]]) -> list[tuple[str, str]]:
    rows = {
        (item["file"], question)
        for item in items
        for question in NAMED
        if item["expected"].get(question) == "fail"
    }
    caught = {
        (item["file"], question)
        for item in items
        for question in NAMED
        if item["expected"].get(question) == "fail" and item[question] == "fail"
    }
    return sorted(rows - caught)


class TestTheRound:
    def test_two_judges_answered_six_tuning_and_ten_held_out_sheets(self) -> None:
        sheets = {name: {item["file"] for item in half(name)} for name in ("tuning", "held_out")}

        assert (len(sheets["tuning"]), len(sheets["held_out"]), len(JUDGED)) == (6, 10, 32)
        assert {item["slot"] for item in JUDGED} == {"j1", "j2"}

    def test_the_tuning_gate_held(self) -> None:
        tuning = half("tuning")

        assert judgements(tuning, "fail").count("fail") == 6
        assert len(judgements(tuning, "fail")) == 8
        assert judgements(tuning, "pass").count("fail") == 0

    def test_both_judges_now_fail_the_stair_seen_through_the_reverse_plate(self) -> None:
        plate = [
            item["set_layout"]
            for item in half("tuning")
            if item["file"] == "lobby-reverse-night-t2"
        ]

        assert plate == ["fail", "fail"]


class TestTheHeldOutCriterion:
    @pytest.fixture
    def held(self) -> list[dict[str, Any]]:
        return half("held_out")

    def test_n_six_labelled_fault_rows(self, held: list[dict[str, Any]]) -> None:
        rows = {
            (item["file"], question)
            for item in held
            for question in NAMED
            if item["expected"].get(question) == "fail"
        }

        assert len(rows) == 6

    def test_r_every_fault_row_caught_and_ten_of_twelve_judgements(
        self, held: list[dict[str, Any]]
    ) -> None:
        faults = judgements(held, "fail")

        assert fault_rows_no_judge_failed(held) == []
        assert (faults.count("fail"), len(faults)) == (10, 12)

    def test_s_one_of_eight_control_judgements_fails_at_the_bound(
        self, held: list[dict[str, Any]]
    ) -> None:
        controls = judgements(held, "pass")

        assert (controls.count("fail"), len(controls)) == (1, 8)
        assert controls.count("fail") / len(controls) <= 0.125

    def test_the_speaker_who_talks_into_the_lens_fails_facing_under_both_judges(
        self, held: list[dict[str, Any]]
    ) -> None:
        take = [item["facing_whom"] for item in held if item["file"] == "s07-h3b-r2c-t1"]

        assert take == ["fail", "fail"]

    def test_set_layout_and_facing_whom_left_the_pending_wording(self) -> None:
        held = {question for each in pending_wordings() for question in each.questions}

        assert held.isdisjoint(NAMED)
