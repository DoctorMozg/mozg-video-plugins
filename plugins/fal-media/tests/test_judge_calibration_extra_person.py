"""The extra_person round, its A/B, the one-clause check and the re-run that cleared it."""

from __future__ import annotations

import json
from typing import Any

from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "extra_person_round.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
PROBES = [item for item in JUDGED if item["half"] == "probe"]
TUNING = [item for item in JUDGED if item["half"] == "tuning"]
HELD_OUT = [item for item in JUDGED if item["half"] == "held_out"]
AB: list[dict[str, Any]] = ROUND["ab"]["judged"]
V3: list[dict[str, Any]] = ROUND["v3"]["judged"]
R2: list[dict[str, Any]] = ROUND["r2"]["judged"]
PAIRS: dict[str, dict[str, dict[str, Any]]] = {}
for each in HELD_OUT:
    PAIRS.setdefault(each["file"], {})[each["slot"]] = each


def gained() -> list[tuple[str, str]]:
    """Slots failed on extra_person now that passed it at 0.18.0."""
    return [
        (i["file"], i["slot"])
        for i in TUNING + HELD_OUT
        if i["extra_person"] == "fail" and i["before"]["extra_person"] != "fail"
    ]


def lost() -> list[tuple[str, str]]:
    """Slots failed on extra_person at 0.18.0 that pass it now."""
    return [
        (i["file"], i["slot"])
        for i in TUNING + HELD_OUT
        if i["extra_person"] != "fail" and i["before"]["extra_person"] == "fail"
    ]


class TestTheRound:
    def test_it_judged_three_probes_twice_the_tuning_half_once_and_the_held_out_half_twice(
        self,
    ) -> None:
        classes = [i["class"] for i in HELD_OUT if i["slot"] == "j1"]
        by_class = {c: classes.count(c) for c in ("rejected", "accepted", "clean")}

        assert (len(PROBES), len(TUNING), len(HELD_OUT)) == (6, 22, 38)
        assert by_class == {"rejected": 12, "accepted": 5, "clean": 2}

    def test_every_probe_judge_allows_the_people_the_prompt_asks_for(self) -> None:
        assert {item["extra_person"] for item in PROBES} == {"pass"}

    def test_the_figures_in_the_glass_still_fail_and_no_slot_gained_a_fail(self) -> None:
        tuning_fails = [i["file"] for i in TUNING if i["extra_person"] == "fail"]

        assert tuning_fails == ["s39-r30"]
        assert gained() == []


class TestWhyItStopped:
    def test_the_duplicate_one_old_judge_failed_as_an_extra_person_passed_both_judges(
        self,
    ) -> None:
        # Both judges failed it under duplicate and people_count instead; its decision held.
        assert lost() == [("s12-a10", "j2")]
        assert {PAIRS["s12-a10"][slot]["decision"] for slot in ("j1", "j2")} == {"redraw"}

    def test_a_held_out_rejected_take_was_passed_by_both_judges(self) -> None:
        # extra_person passed it before and after; both judges dropped the old end_state fail.
        passed = [
            (i["file"], i["slot"])
            for i in HELD_OUT
            if i["class"] == "rejected" and i["decision"] == "pass"
        ]

        assert passed == [("s37-r30", "j1"), ("s37-r30", "j2")]

    def test_the_two_judges_agreed_on_extra_person_for_every_held_out_take(self) -> None:
        agreed = [f for f, p in PAIRS.items() if p["j1"]["extra_person"] == p["j2"]["extra_person"]]

        assert (len(agreed), len(PAIRS)) == (19, 19)


def ab_count(file: str, arm: str, key: str, value: str) -> int:
    return sum(i[key] == value for i in AB if i["file"] == file and i["arm"] == arm)


class TestTheAB:
    def test_four_judges_judged_each_arm_of_each_missed_take(self) -> None:
        arms = {(i["file"], i["arm"]) for i in AB}

        assert len(AB) == 16
        assert arms == {(f, a) for f in ("s12-a10", "s37-r30") for a in ("new", "old")}

    def test_the_new_text_alone_lets_the_wrong_end_of_s37_through(self) -> None:
        # Only the extra_person line differs between the arms, yet end_state moves with it.
        ends = [ab_count("s37-r30", arm, "end_state", "fail") for arm in ("old", "new")]
        passes = [ab_count("s37-r30", arm, "decision", "pass") for arm in ("old", "new")]

        assert (ends, passes) == ([4, 0], [0, 3])

    def test_neither_text_fails_the_duplicate_as_an_extra_person(self) -> None:
        caught = [
            (
                ab_count("s12-a10", arm, "extra_person", "fail"),
                ab_count("s12-a10", arm, "duplicate", "fail"),
            )
            for arm in ("old", "new")
        ]

        assert caught == [(0, 4), (0, 4)]
        assert {i["decision"] for i in AB if i["file"] == "s12-a10"} == {"redraw"}


class TestTheOneClauseText:
    def test_it_keeps_the_wrong_end_of_s37_failed(self) -> None:
        s37 = [i for i in V3 if i["file"] == "s37-r30"]

        assert [i["end_state"] for i in s37] == ["fail"] * 4
        assert {i["decision"] for i in s37} == {"flag"}

    def test_every_probe_judge_allows_the_people_the_prompt_asks_for(self) -> None:
        probes = [i["extra_person"] for i in V3 if i["file"].startswith("probe-")]

        assert probes == ["pass"] * 6

    def test_the_figures_in_the_glass_still_fail(self) -> None:
        assert [i["extra_person"] for i in V3 if i["file"] == "s39-r30"] == ["fail", "fail"]


class TestTheReRun:
    def test_it_judged_the_tuning_half_once_and_the_held_out_half_twice(self) -> None:
        halves = [i["half"] for i in R2]

        assert (halves.count("tuning"), halves.count("held_out")) == (22, 38)

    def test_the_figures_in_the_glass_fail_and_no_slot_moved_on_extra_person(self) -> None:
        moved = [i["file"] for i in R2 if i["extra_person"] != i["before"]["extra_person"]]

        assert [i["extra_person"] for i in R2 if i["file"] == "s39-r30"] == ["fail"]
        assert moved == []

    def test_no_judge_passes_a_held_out_rejected_take(self) -> None:
        passed = [
            (i["file"], i["slot"])
            for i in R2
            if i["half"] == "held_out" and i["class"] == "rejected" and i["decision"] == "pass"
        ]

        assert passed == []

    def test_the_judges_split_on_extra_person_only_over_the_duplicate(self) -> None:
        # The same split as at 0.18.0: one of the two judges fails the duplicate as an extra person.
        pairs: dict[str, set[str]] = {}
        for i in R2:
            if i["half"] == "held_out":
                pairs.setdefault(i["file"], set()).add(i["extra_person"])

        assert len(pairs) == 19
        assert [f for f, results in pairs.items() if len(results) > 1] == ["s12-a10"]


class TestThePending:
    def test_the_re_run_cleared_the_wording(self) -> None:
        assert "0.26-14b" not in {each.item for each in pending_wordings()}
