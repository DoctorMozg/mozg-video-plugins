"""The colour-look and held-prop round: props reverted, colour cleared by a narrower wording."""

from __future__ import annotations

import json
from typing import Any

from fal_judge_calibration import CALIBRATION, pending_wordings

ROUND = json.loads((CALIBRATION / "colour_prop_round.json").read_text(encoding="utf-8"))
JUDGED: list[dict[str, Any]] = ROUND["judged"]
PROBES = [item for item in JUDGED if item["half"] == "probe"]
TUNING = [item for item in JUDGED if item["half"] == "tuning"]
HELD_OUT = [item for item in JUDGED if item["half"] == "held_out"]
ROUND3: list[dict[str, Any]] = ROUND["round3"]["judged"]
FIRST = [item for item in HELD_OUT if item["slot"] == "j1"]


class TestTheRound:
    def test_it_judged_the_tuning_half_and_two_judges_of_two_probe_takes(self) -> None:
        assert (len(TUNING), len(PROBES)) == (22, 4)

    def test_a_declared_look_holds_colour_on_the_probes(self) -> None:
        assert {item["colour_holds"] for item in PROBES} == {"pass"}

    def test_the_held_prop_that_vanishes_was_not_failed_on_either_probe(self) -> None:
        # The expected fail never came, which is why the round did not go on to the held-out half.
        assert {item["prop_pops"] for item in PROBES} == {"pass"}

    def test_the_tuning_half_gained_no_fail_and_lost_two(self) -> None:
        gained = [
            i["file"]
            for i in TUNING
            for k in ("colour_holds", "prop_pops")
            if i[k] == "fail" and i["before"][k] != "fail"
        ]
        lost = [
            i["file"]
            for i in TUNING
            for k in ("colour_holds", "prop_pops")
            if i[k] != "fail" and i["before"][k] == "fail"
        ]

        assert (gained, lost) == ([], ["s39-r30", "s43-r30"])


class TestTheHeldOutHalf:
    def test_it_judged_nineteen_takes_twice(self) -> None:
        classes = [i["class"] for i in FIRST]
        by_class = {c: classes.count(c) for c in ("rejected", "accepted", "clean")}

        assert (len(HELD_OUT), by_class) == (38, {"rejected": 12, "accepted": 5, "clean": 2})

    def test_the_colour_fault_the_old_judge_caught_was_missed_by_both_judges(self) -> None:
        caught = {i["slot"]: i["colour_holds"] for i in HELD_OUT if i["file"] == "s22-a10"}

        assert caught == {"j1": "pass", "j2": "pass"}

    def test_one_judge_failed_colour_on_a_take_labelled_colour_clean(self) -> None:
        false_fails = [(i["file"], i["slot"]) for i in HELD_OUT if i["colour_holds"] == "fail"]

        assert false_fails == [("s42-x1", "j1")]


class TestThePending:
    def test_neither_the_colour_nor_the_prop_wording_is_pending(self) -> None:
        names = [each.name for each in pending_wordings()]

        colour, prop = "declared look decides a colour drain", "a held prop must stay in the hand"

        assert not {colour, prop} & set(names)


class TestTheNarrowerColourWording:
    def test_the_probes_pass_and_no_tuning_slot_fails_colour(self) -> None:
        part = [item for item in ROUND3 if item["half"] in ("probe", "tuning")]

        assert (len(part), {item["colour_holds"] for item in part}) == (26, {"pass"})

    def test_only_the_planted_colour_fault_fails_and_both_judges_fail_it(self) -> None:
        held_out = [item for item in ROUND3 if item["half"] == "held_out"]
        fails = [(i["file"], i["slot"]) for i in held_out if i["colour_holds"] == "fail"]

        assert (len(held_out), fails) == (38, [("s22-a10", "j1"), ("s22-a10", "j2")])
