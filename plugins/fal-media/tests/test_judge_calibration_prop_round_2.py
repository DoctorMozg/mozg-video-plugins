"""The second prop_shape round: not met, as a prompt that names another prop still wins."""

from __future__ import annotations

import json
from typing import Any

from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "prop_round_2.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
HELD_OUT = ("h1", "h2")


def judgements(label: str, stages: tuple[str, ...]) -> list[str]:
    """Each prop_shape answer on a row labelled `label` in the given stages."""
    return [
        item["prop_shape"]
        for item in JUDGED
        if item["stage"] in stages and item["expected"]["prop_shape"] == label
    ]


def fault_items(stages: tuple[str, ...]) -> list[dict[str, Any]]:
    return [
        item
        for item in JUDGED
        if item["stage"] in stages and item["expected"]["prop_shape"] == "fail"
    ]


def fault_rows_no_judge_failed(stages: tuple[str, ...]) -> list[str]:
    faults = fault_items(stages)
    caught = {item["file"] for item in faults if item["prop_shape"] == "fail"}
    return sorted({item["file"] for item in faults} - caught)


class TestTheRound:
    def test_two_judges_answered_every_sheet_of_the_four_stages(self) -> None:
        sheets = {(item["stage"], item["file"]) for item in JUDGED}

        assert (len(sheets), len(JUDGED)) == (22, 44)
        assert {item["stage"] for item in JUDGED} == {"t1", "t2", "h1", "h2"}


class TestTheTuningRows:
    def test_t1_falls_short_of_the_bar_of_six(self) -> None:
        faults = judgements("fail", ("t1",))

        assert (faults.count("fail"), len(faults)) == (2, 8)

    def test_t1_failed_the_take_that_drew_the_picture_over_the_prompt(self) -> None:
        controls = judgements("pass", ("t1",))

        assert (controls.count("fail"), len(controls)) == (2, 2)

    def test_t2_caught_every_drifted_prop_under_its_original_request(self) -> None:
        faults = judgements("fail", ("t2",))

        assert (faults.count("fail"), len(faults)) == (8, 8)


class TestTheHeldOutRows:
    def test_n_three_fault_rows(self) -> None:
        assert len({item["file"] for item in fault_items(HELD_OUT)}) == 3

    def test_r_misses_one_row_and_the_share_of_three_quarters(self) -> None:
        faults = judgements("fail", HELD_OUT)

        assert (faults.count("fail"), len(faults)) == (4, 6)
        assert fault_rows_no_judge_failed(HELD_OUT) == ["s02-t1"]

    def test_s_two_of_twenty_controls_fail(self) -> None:
        controls = judgements("pass", HELD_OUT)

        assert (controls.count("fail"), len(controls)) == (2, 20)

    def test_prop_shape_stays_pending(self) -> None:
        held = {question for each in pending_wordings() for question in each.questions}

        assert "prop_shape" in held
