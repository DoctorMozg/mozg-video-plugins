"""The round on prop_shape and eyes_off_lens: the eyes held, the prop shapes did not."""

from __future__ import annotations

import json
from typing import Any

from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "prop_eyes_round.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
PROP_STAGES = ("stage_1_redrawn", "stage_2")


def judgements(family: str, label: str, stages: tuple[str, ...] | None = None) -> list[str]:
    """Each answer of a family's question on a row labelled `label`, as the judge gave it."""
    return [
        item[question]
        for item in JUDGED
        if stages is None or item["stage"] in stages
        for question, expected in item["expected"].items()
        if question.startswith(family) and expected == label
    ]


def fault_rows_no_judge_failed(family: str) -> list[tuple[str, str]]:
    rows = {
        (item["file"], question)
        for item in JUDGED
        for question, expected in item["expected"].items()
        if question.startswith(family) and expected == "fail"
    }
    caught = {
        (item["file"], question)
        for item in JUDGED
        for question, expected in item["expected"].items()
        if question.startswith(family) and expected == "fail" and item[question] == "fail"
    }
    return sorted(rows - caught)


class TestTheRound:
    def test_two_judges_answered_every_judged_sheet(self) -> None:
        sheets = {(item["stage"], item["file"]) for item in JUDGED}

        assert (len(sheets), len(JUDGED)) == (19, 38)
        assert {item["slot"] for item in JUDGED} == {"j1", "j2"}

    def test_the_prop_rows_come_only_from_sheets_that_could_open_the_prop_pictures(self) -> None:
        stages = {item["stage"] for item in JUDGED if "prop_shape" in item["expected"]}

        assert stages == set(PROP_STAGES)


class TestTheEyesHeld:
    def test_n_three_fault_rows_each_failed_by_a_judge(self) -> None:
        rows = {
            (item["file"], question)
            for item in JUDGED
            for question, expected in item["expected"].items()
            if question.startswith("eyes_off_lens") and expected == "fail"
        }

        assert len(rows) == 3
        assert fault_rows_no_judge_failed("eyes_off_lens") == []

    def test_r_five_of_six_fault_judgements_fail(self) -> None:
        faults = judgements("eyes_off_lens", "fail")

        assert (faults.count("fail"), len(faults)) == (5, 6)

    def test_s_no_control_judgement_fails(self) -> None:
        controls = judgements("eyes_off_lens", "pass")

        assert (controls.count("fail"), len(controls)) == (0, 8)


class TestThePropShapesDidNot:
    def test_the_redrawn_takes_caught_both_props_that_drifted(self) -> None:
        faults = judgements("prop_shape", "fail", ("stage_1_redrawn",))

        assert (faults.count("fail"), len(faults)) == (3, 4)

    def test_no_judge_failed_a_prop_the_prompt_renamed_for_the_shot(self) -> None:
        faults = judgements("prop_shape", "fail", ("stage_2",))

        assert (faults.count("fail"), len(faults)) == (0, 8)

    def test_r_falls_short_over_all_labelled_prop_rows(self) -> None:
        faults = judgements("prop_shape", "fail")
        controls = judgements("prop_shape", "pass")

        assert (faults.count("fail"), len(faults)) == (3, 12)
        assert len(fault_rows_no_judge_failed("prop_shape")) == 4
        assert (controls.count("fail"), len(controls)) == (1, 16)

    def test_prop_shape_stays_pending(self) -> None:
        held = {question for each in pending_wordings() for question in each.questions}

        assert "prop_shape" in held
