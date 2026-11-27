"""The two takes of a joint, each found through its redraw chain, and a redraw that keeps a joint
whole."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from fal_judge_docs import a_clip_request, everything_passes, failed
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import scan_of
from fal_plan_docs import ABSENT, Json, parsed, plan, request
from falkit.command import EXIT_OK
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_pairs import current_take, joins_of, pair_of, pairs_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Plan

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
CARRIED = ["the rope in his right hand"]
OUT: Json = {
    "id": "j1",
    "with": "b",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": CARRIED,
}
IN: Json = OUT | {"with": "a", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.25}


def take(name: str, *joins: Json, **changes: object) -> Json:
    return request(id=name, joins=list(joins) or ABSENT, **changes)


def redraw(name: str, of: str) -> Json:
    """A redraw as `judge redraw` writes it: the root named, and no joins of its own."""
    return take(name, redraws=of)


def joined(*requests: Json) -> Plan:
    return parsed(plan(*requests, contract_version="0.7.0"))


class TestTheTwoTakes:
    def test_a_cut_pairs_the_take_that_ends_at_it_with_the_one_that_starts(self) -> None:
        pair = pair_of(joined(take("a", OUT), take("b", IN)), "j1")

        assert (pair.id, pair.kind, pair.carried) == ("j1", "cut", tuple(CARRIED))
        assert (pair.earlier.named.id, pair.earlier.current.id, pair.earlier.at_s) == (
            "a",
            "a",
            1.5,
        )
        assert (pair.later.named.id, pair.later.current.id, pair.later.at_s) == ("b", "b", 0.25)

    def test_a_side_that_was_drawn_again_stands_for_its_newest_redraw(self) -> None:
        found = joined(
            take("a", OUT), take("b", IN), redraw("b-redraw1", "b"), redraw("b-redraw2", "b")
        )

        pair = pair_of(found, "j1")

        assert (pair.later.named.id, pair.later.current.id) == ("b", "b-redraw2")
        assert pair.earlier.current.id == "a"

    def test_the_earlier_side_follows_its_chain_too(self) -> None:
        pair = pair_of(joined(take("a", OUT), redraw("a-redraw1", "a"), take("b", IN)), "j1")

        assert pair.earlier.current.id == "a-redraw1"

    def test_two_windows_of_one_take_pair_the_take_with_itself(self) -> None:
        sides = [OUT | {"with": "a"}, IN | {"with": "a", "at_s": 2.0}]

        pair = pair_of(joined(take("a", *sides)), "j1")

        assert (pair.earlier.current.id, pair.later.current.id) == ("a", "a")
        assert (pair.earlier.at_s, pair.later.at_s) == (1.5, 2.0)

    def test_every_joint_is_paired_in_the_order_it_is_written(self) -> None:
        second = {"id": "j2", "with": "c", "shot": "s2", "with_shot": "s3", "at_s": 3.0}
        found = joined(
            take("a", OUT),
            take("b", IN, OUT | second),
            take("c", IN | second | {"with": "b", "shot": "s3", "with_shot": "s2"}),
        )

        assert [(p.id, p.earlier.named.id, p.later.named.id) for p in pairs_of(found)] == [
            ("j1", "a", "b"),
            ("j2", "b", "c"),
        ]

    def test_a_joint_the_plan_lacks_is_refused_with_the_ones_it_has(self) -> None:
        with pytest.raises(Refusal, match=r"plan demo has no joint 'j9'; its joints: j1"):
            pair_of(joined(take("a", OUT), take("b", IN)), "j9")

    def test_a_plan_without_joints_says_so(self) -> None:
        with pytest.raises(Refusal, match="its joints: none"):
            pair_of(joined(take("a")), "j1")


class TestTheChainOfATake:
    def test_a_redraw_has_the_joins_of_the_request_its_chain_starts_from(self) -> None:
        found = joined(take("a", OUT), take("b", IN), redraw("b-redraw1", "b"))
        again = found.step("b-redraw1")
        assert again is not None

        assert [join.id for join in joins_of(found, again)] == ["j1"]

    def test_a_request_never_drawn_again_is_its_own_newest_take(self) -> None:
        found = joined(take("a", OUT), take("b", IN))
        named = found.step("a")
        assert named is not None

        assert current_take(found, named) is named

    @pytest.mark.parametrize("call", [joins_of, current_take])
    def test_what_is_no_request_is_refused(self, call: Callable[..., object]) -> None:
        with pytest.raises(ValueError, match="step must be a Step, got 'a'"):
            call(joined(take("a")), "a")


class TestARedrawOfAJoinedTake:
    @pytest.fixture
    def rig(self, make_judge: MakeJudge) -> JudgeRig:
        prompt = {"duration": "4", "prompt": "Mara turns to the sea."}
        laid = make_judge(
            a_clip_request("shot", input=prompt, joins=[OUT | {"with": "next"}]),
            a_clip_request("next", joins=[IN | {"with": "shot"}]),
        )
        laid.lay(Laid("shot", kind="video", seconds=3.0))
        laid.keep_scan("shot", CALM)
        return laid

    def sheet_at_the_joint(self, rig: JudgeRig, step: str) -> Json:
        sheet = rig.take_sheet(step, CALM)
        return everything_passes(
            replace(sheet, take=TakeFacts(CALM, plan_layout(CALM, {"j1": 1.5})))
        )

    def test_it_carries_no_joins_and_the_plan_still_pairs_through_it(self, rig: JudgeRig) -> None:
        answer = self.sheet_at_the_joint(rig, "shot")
        answer["answers"]["Q1"] = failed("six fingers", "Mara has five fingers.")  # type: ignore[index]

        done = rig.redraw("shot", rig.write_answer(answer))

        assert done.status == EXIT_OK, done.err
        assert "joins" not in rig.request_now("shot-redraw1")
        assert pair_of(parsed(rig.plan_now()), "j1").earlier.current.id == "shot-redraw1"

    def test_its_take_is_judged_with_the_out_point_of_the_joint(self, rig: JudgeRig) -> None:
        answer = self.sheet_at_the_joint(rig, "shot")
        answer["answers"]["Q1"] = failed("six fingers", "Mara has five fingers.")  # type: ignore[index]
        rig.redraw("shot", rig.write_answer(answer))
        rig.lay(Laid("shot-redraw1", kind="video", seconds=3.0))
        rig.keep_scan("shot-redraw1", CALM)
        passed = self.sheet_at_the_joint(rig, "shot-redraw1")

        done = rig.record(
            "shot-redraw1", rig.write_answer(passed | {"observed": {"E1": {"light": "low sun"}}})
        )

        assert done.status == EXIT_OK, done.err
        [seen] = rig.record_of(rig.files["shot-redraw1#1"])["observed"]
        assert (seen["join"], seen["at_s"], seen["ref"]) == ("j1", 1.5, "E1")
