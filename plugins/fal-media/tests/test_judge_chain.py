"""Chains of fixes and redraws, and who takes the picture or the take of a request."""

from __future__ import annotations

import pytest
from fal_judge_docs import toy_plan
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    Json,
    clip_from,
    linked,
    parsed,
    plate,
    shot_payload,
    status_for,
)
from falkit.judge_chain import (
    build_on,
    chain_members,
    chain_root,
    fixes_in_chain,
    has_fix,
    holders_of,
    later_in_chain,
    redraws_in_chain,
    with_calls,
)
from falkit.plan_model import Plan, Step

SCENE_CALL = Call("c-scene", PLATE, PIER, url=LINK)
SHOT_CALL = Call("c-shot", FROM_IMAGES, shot_payload(LINK))


def fix_of(target: str, number: int) -> Json:
    """The request `scene-fix<number>` as `judge fix` writes it, repairing `target`."""
    return plate(
        id=f"scene-fix{number}",
        fixes=target,
        depends_on=[target],
        input={"prompt": "repair", "image_urls": [f"@ref:{target}"]},
    )


def redraw_of(number: int, root: str = "scene") -> Json:
    """The request `<root>-redraw<number>` as `judge redraw` writes it."""
    return plate(id=f"{root}-redraw{number}", redraws=root)


def plan_of(*requests: Json) -> Plan:
    return parsed(toy_plan(*requests))


def at(plan: Plan, name: str) -> Step:
    step = plan.step(name)
    assert step is not None, f"the plan has no request {name}"
    return step


def ids(steps: tuple[Step, ...]) -> list[str]:
    return [each.id for each in steps]


class TestChains:
    def chain(self) -> Plan:
        return plan_of(plate(id="scene"), fix_of("scene", 1), fix_of("scene-fix1", 2))

    def test_the_root_of_a_chain_is_the_request_that_fixes_nothing(self) -> None:
        plan = self.chain()

        for name in ("scene", "scene-fix1", "scene-fix2"):
            assert chain_root(plan, at(plan, name)).id == "scene"

    def test_the_fixes_are_counted_from_any_member_of_the_chain(self) -> None:
        plan = self.chain()

        counts = [fixes_in_chain(plan, at(plan, n)) for n in ("scene", "scene-fix1", "scene-fix2")]
        assert counts == [2, 2, 2]

    def test_a_request_with_no_fix_has_none_in_its_chain(self) -> None:
        plan = plan_of(plate(id="scene"), plate(id="other"))

        assert fixes_in_chain(plan, at(plan, "other")) == 0

    def test_only_a_repaired_picture_has_a_fix(self) -> None:
        plan = self.chain()

        assert has_fix(plan, at(plan, "scene"))
        assert has_fix(plan, at(plan, "scene-fix1"))
        assert not has_fix(plan, at(plan, "scene-fix2"))

    def test_a_chain_that_loops_ends_the_walk_instead_of_hanging(self) -> None:
        plan = plan_of(
            plate(id="a", fixes="b", depends_on=["b"]), plate(id="b", fixes="a", depends_on=["a"])
        )

        assert chain_root(plan, at(plan, "a")).id in {"a", "b"}
        assert fixes_in_chain(plan, at(plan, "a")) >= 1

    def test_a_fix_of_a_missing_request_stops_at_the_fix(self) -> None:
        plan = plan_of(plate(id="orphan-fix1", fixes="gone"))

        assert chain_root(plan, at(plan, "orphan-fix1")).id == "orphan-fix1"

    def test_something_that_is_not_a_plan_is_refused(self) -> None:
        plan = self.chain()

        with pytest.raises(ValueError, match="plan must be a Plan"):
            chain_root({}, at(plan, "scene"))  # type: ignore[arg-type]


class TestRedrawsInAChain:
    def chain(self) -> Plan:
        return plan_of(
            plate(id="scene"),
            fix_of("scene", 1),
            fix_of("scene-fix1", 2),
            redraw_of(1),
            redraw_of(2),
        )

    def test_a_redraw_points_back_to_the_root_and_so_does_a_fix_of_the_chain(self) -> None:
        plan = self.chain()

        for name in ("scene", "scene-fix1", "scene-fix2", "scene-redraw1", "scene-redraw2"):
            assert chain_root(plan, at(plan, name)).id == "scene"

    def test_the_redraws_are_counted_from_any_member_of_the_chain(self) -> None:
        plan = self.chain()

        assert {redraws_in_chain(plan, each) for each in plan.steps} == {2}

    def test_the_fixes_and_the_redraws_are_counted_apart(self) -> None:
        plan = self.chain()

        assert fixes_in_chain(plan, at(plan, "scene-redraw2")) == 2
        assert redraws_in_chain(plan, at(plan, "scene")) == 2

    def test_a_chain_of_fixes_only_holds_no_redraw(self) -> None:
        plan = plan_of(plate(id="scene"), fix_of("scene", 1))

        assert redraws_in_chain(plan, at(plan, "scene")) == 0

    def test_two_chains_are_counted_each_for_itself(self) -> None:
        plan = plan_of(
            plate(id="scene"),
            redraw_of(1),
            plate(id="other"),
            redraw_of(1, "other"),
            redraw_of(2, "other"),
        )

        assert redraws_in_chain(plan, at(plan, "scene")) == 1
        assert redraws_in_chain(plan, at(plan, "other-redraw2")) == 2

    def test_the_members_of_a_chain_are_in_file_order(self) -> None:
        plan = self.chain()

        assert ids(chain_members(plan, at(plan, "scene-redraw1"))) == [
            "scene",
            "scene-fix1",
            "scene-fix2",
            "scene-redraw1",
            "scene-redraw2",
        ]

    def test_what_stands_after_a_request_is_its_output_replaced(self) -> None:
        plan = self.chain()

        assert later_in_chain(plan, at(plan, "scene-fix2")) == ("scene-redraw1", "scene-redraw2")
        assert later_in_chain(plan, at(plan, "scene-redraw2")) == ()

    def test_a_request_outside_the_chain_has_nothing_after_it(self) -> None:
        plan = plan_of(plate(id="scene"), redraw_of(1), plate(id="other"))

        assert later_in_chain(plan, at(plan, "other")) == ()

    def test_a_redraw_of_a_missing_request_stops_at_the_redraw(self) -> None:
        plan = plan_of(plate(id="orphan-redraw1", redraws="gone"))

        assert chain_root(plan, at(plan, "orphan-redraw1")).id == "orphan-redraw1"


class TestWhoTakesAPicture:
    def plan(self) -> Plan:
        return plan_of(
            plate(id="scene"),
            clip_from("scene"),
            linked("later", "shot"),
            linked("by-wait-only", "scene", by="depends_on"),
        )

    def test_holders_are_the_requests_with_the_picture_in_their_input(self) -> None:
        assert ids(holders_of(self.plan(), "scene")) == ["shot"]

    def test_those_who_build_on_a_picture_include_what_takes_it_through_others(self) -> None:
        assert ids(build_on(self.plan(), "scene")) == ["shot", "later"]

    def test_a_wait_that_the_input_does_not_use_takes_nothing(self) -> None:
        assert "by-wait-only" not in ids(build_on(self.plan(), "scene"))

    def test_a_request_is_not_counted_as_building_on_itself(self) -> None:
        assert "scene" not in ids(build_on(self.plan(), "scene"))

    def test_a_loop_of_two_requests_does_not_make_the_picture_build_on_itself(self) -> None:
        loop = plan_of(linked("scene", "shot"), linked("shot", "scene"))

        assert ids(build_on(loop, "scene")) == ["shot"]

    def test_the_calls_among_them_are_named(self) -> None:
        plan = self.plan()
        status = status_for(plan, SCENE_CALL, SHOT_CALL)

        assert with_calls(status, build_on(plan, "scene")) == ("shot",)

    def test_without_calls_nobody_is_named(self) -> None:
        plan = self.plan()

        assert with_calls(status_for(plan, SCENE_CALL), build_on(plan, "scene")) == ()

    def test_a_call_sent_with_another_input_does_not_count(self) -> None:
        # A re-exported plan keeps the old plan's calls of the shot, made from another picture.
        plan = self.plan()
        old = Call("c-old-shot", FROM_IMAGES, shot_payload("https://fal.media/files/old.png"))
        status = status_for(plan, SCENE_CALL, old)

        shot = status.status_of("shot")
        assert shot is not None
        assert [entry.tool_use_id for entry in shot.altered] == ["c-old-shot"]
        assert with_calls(status, build_on(plan, "scene")) == ()

    def test_a_call_whose_input_cannot_be_worked_out_yet_still_counts(self) -> None:
        # No call of the scene yet, so the shot's input waits and cannot prove its call differs.
        plan = self.plan()
        status = status_for(plan, SHOT_CALL)

        shot = status.status_of("shot")
        assert shot is not None
        assert shot.waiting_for == ("scene",)
        assert with_calls(status, build_on(plan, "scene")) == ("shot",)


class TestWhoTakesATake:
    def plan(self) -> Plan:
        tail = plate(id="tail", input={"prompt": "continues", "image_urls": ["@tail:shot:1"]})
        part = plate(id="part", input={"prompt": "cut", "image_urls": ["@part:shot:0:2"]})
        return plan_of(plate(id="scene"), clip_from("scene"), tail, part)

    def test_a_request_that_takes_the_tail_of_a_take_holds_it(self) -> None:
        assert ids(holders_of(self.plan(), "shot")) == ["tail", "part"]

    def test_a_request_that_takes_a_part_of_a_take_builds_on_it(self) -> None:
        assert "part" in ids(build_on(self.plan(), "shot"))

    def test_those_that_took_the_picture_of_the_take_through_it_are_named(self) -> None:
        assert ids(build_on(self.plan(), "scene")) == ["shot", "tail", "part"]
