"""The money kept for redraws: which requests get a room, its price, the chain bound, the text."""

from __future__ import annotations

import pytest
from fal_motion_docs import framed_clip
from fal_plan_docs import Json, clip_from, plate, shipped_estimator, shipped_schemas, voice
from fal_reserve_docs import fix_of, plan_of, redraw_of, stills
from falkit.estimate_cli import price_plan
from falkit.estimate_judge import judge_reserve
from falkit.estimate_redraw import redraw_reserve
from falkit.estimate_render import (
    Outcome,
    Unpriced,
    plan_document,
    plan_text,
    total_text,
    totals_of,
)
from falkit.estimate_reserve import JudgeReserve, RedrawLine, RedrawReserve
from falkit.judge_standing import MAX_FIXES, MAX_REDRAWS
from falkit.plan_model import Plan

# fal-ai/nano-banana-pro/edit at 1K: $0.15 an image, and the worst case adds 5 %.
EDIT_1K = 0.1575


def priced(plan: Plan) -> list[Outcome]:
    return price_plan(plan, shipped_estimator(), shipped_schemas())


def reserve_of(plan: Plan) -> RedrawReserve:
    return redraw_reserve(plan, priced(plan))


def worst_of(plan: Plan, step_id: str) -> float:
    [found] = [each for each in priced(plan) if each.name == step_id]
    assert not isinstance(found, Unpriced)
    return found.estimate.worst_case_usd


def room(reserve: RedrawReserve, step_id: str) -> RedrawLine:
    [found] = [line for line in reserve.lines if line.request == step_id]
    return found


class TestWhichRequestsGetARoom:
    def test_a_picture_with_no_redraw_may_get_two(self) -> None:
        plan = plan_of(*stills("1K"))

        reserve = reserve_of(plan)

        assert reserve.lines == (RedrawLine("s1", MAX_REDRAWS, worst_of(plan, "s1")),)
        assert reserve.redraws == 2
        assert reserve.usd == pytest.approx(2 * worst_of(plan, "s1"))

    def test_the_budget_is_two_a_request(self) -> None:
        assert MAX_REDRAWS == 2

    def test_a_take_gets_a_room_too(self) -> None:
        plan = plan_of(plate(id="p"), clip_from("p"))

        assert [line.request for line in reserve_of(plan).lines] == ["p", "shot"]

    def test_requests_that_make_neither_a_picture_nor_a_take_get_none(self) -> None:
        plan = plan_of(voice(), plate(id="p"))

        assert [line.request for line in reserve_of(plan).lines] == ["p"]

    def test_a_plan_with_no_picture_or_take_keeps_nothing(self) -> None:
        reserve = reserve_of(plan_of(voice()))

        assert reserve == RedrawReserve()
        assert reserve.usd == 0
        assert reserve.redraws == 0

    def test_every_request_gets_its_own_line(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K", "1K", "1K")))

        assert [line.request for line in reserve.lines] == ["s1", "s2", "s3"]
        assert reserve.redraws == 3 * MAX_REDRAWS


class TestRedrawsAlreadyInThePlan:
    def test_a_redraw_takes_one_off_the_room_of_its_root(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), redraw_of("s1", 1)))

        assert room(reserve, "s1").redraws_left == 1

    def test_both_redraws_leave_nothing_to_keep(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), redraw_of("s1", 1), redraw_of("s1", 2)))

        assert reserve == RedrawReserve()

    def test_a_redraw_is_not_given_a_room_of_its_own(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), redraw_of("s1", 1)))

        assert [line.request for line in reserve.lines] == ["s1"]

    def test_the_redraws_of_another_chain_do_not_count(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K", "1K"), redraw_of("s1", 1), redraw_of("s1", 2)))

        assert [(line.request, line.redraws_left) for line in reserve.lines] == [("s2", 2)]

    def test_fixes_in_the_chain_take_none_off(self) -> None:
        plan = plan_of(*stills("1K"), fix_of("s1", 1), fix_of("scene-fix1", 2))

        assert room(reserve_of(plan), "s1").redraws_left == MAX_REDRAWS

    def test_a_redraw_after_both_fixes_leaves_one(self) -> None:
        plan = plan_of(*stills("1K"), fix_of("s1", 1), fix_of("scene-fix1", 2), redraw_of("s1", 1))

        assert room(reserve_of(plan), "s1").redraws_left == 1

    def test_a_redraw_of_a_missing_request_has_no_room_and_takes_none_from_others(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), redraw_of("gone", 1)))

        assert [(line.request, line.redraws_left) for line in reserve.lines] == [("s1", 2)]


class TestThePriceOfARedraw:
    def test_it_is_the_worst_case_of_the_request_itself(self) -> None:
        plan = plan_of(*stills("1K", "4K"))

        reserve = reserve_of(plan)

        assert [line.redraw_usd for line in reserve.lines] == [
            worst_of(plan, "s1"),
            worst_of(plan, "s2"),
        ]
        assert reserve.lines[0].redraw_usd < reserve.lines[1].redraw_usd

    def test_a_take_is_priced_as_a_take_and_not_as_a_picture(self) -> None:
        plan = plan_of(plate(id="p"), clip_from("p"))

        reserve = reserve_of(plan)

        assert room(reserve, "shot").redraw_usd == worst_of(plan, "shot")
        assert room(reserve, "shot").redraw_usd > room(reserve, "p").redraw_usd

    def test_the_line_is_the_rooms_left_times_the_price(self) -> None:
        line = RedrawLine("s1", 2, 0.5)

        assert line.usd == pytest.approx(1.0)

    def test_a_request_that_cannot_be_priced_is_left_out_and_the_reason_is_a_note(self) -> None:
        plan = plan_of(*stills("1K", "1K"))
        outcomes = [priced(plan)[0], Unpriced("s2", "some/endpoint", "no price rule")]

        reserve = redraw_reserve(plan, outcomes)

        assert [line.request for line in reserve.lines] == ["s1"]
        assert reserve.notes == ("s2: its redraws cannot be priced (no price rule)",)

    def test_a_request_with_no_outcome_at_all_is_a_note_too(self) -> None:
        plan = plan_of(*stills("1K"))

        reserve = redraw_reserve(plan, [])

        assert reserve.lines == ()
        assert reserve.notes == ("s1: its redraws cannot be priced (no price was given)",)


class TestTheBoundOfAChain:
    """A chain costs at most its root, two fixes (a still only) and two redraws."""

    def chain_cost(self, *requests: Json) -> float:
        plan = plan_of(*stills("1K"), *requests)
        outcomes = priced(plan)
        spent = totals_of(outcomes).worst_case_usd
        kept = judge_reserve(plan, shipped_estimator(), shipped_schemas()).usd
        return spent + kept + redraw_reserve(plan, outcomes).usd

    def bound(self) -> float:
        root = worst_of(plan_of(*stills("1K")), "s1")
        return root + MAX_FIXES * EDIT_1K + MAX_REDRAWS * root

    @pytest.mark.parametrize(
        "requests",
        [
            (),
            (fix_of("s1", 1),),
            (fix_of("s1", 1), fix_of("scene-fix1", 2)),
            (redraw_of("s1", 1),),
            (redraw_of("s1", 1), redraw_of("s1", 2)),
            (fix_of("s1", 1), redraw_of("s1", 1)),
            (fix_of("s1", 1), fix_of("scene-fix1", 2), redraw_of("s1", 1), redraw_of("s1", 2)),
        ],
        ids=["none", "fix", "two fixes", "redraw", "two redraws", "fix, redraw", "all four"],
    )
    def test_it_never_goes_over_the_bound_whatever_is_in_the_plan(
        self, requests: tuple[Json, ...]
    ) -> None:
        assert self.chain_cost(*requests) <= self.bound() + 1e-9

    def test_a_chain_with_nothing_in_it_yet_costs_exactly_the_bound(self) -> None:
        assert self.chain_cost() == pytest.approx(self.bound())

    def test_a_fix_made_moves_money_from_the_reserve_to_the_plan_and_the_total_stays(self) -> None:
        assert self.chain_cost(fix_of("s1", 1)) == pytest.approx(self.chain_cost())

    def test_a_redraw_made_drops_the_edits_it_makes_impossible_from_the_reserve(self) -> None:
        assert self.chain_cost(redraw_of("s1", 1)) < self.chain_cost()


class TestAFrameOfATake:
    def frame_and_take(self) -> Plan:
        return plan_of(plate(id="from"), framed_clip("from"))

    def test_a_take_whose_first_frame_needs_a_fix_has_the_frames_own_fix_reserve(self) -> None:
        plan = self.frame_and_take()

        fixes = judge_reserve(plan, shipped_estimator(), shipped_schemas())

        assert [(line.request, line.edits_left) for line in fixes.lines] == [("from", MAX_FIXES)]

    def test_the_take_redraw_reserve_holds_no_price_for_that_fix(self) -> None:
        plan = self.frame_and_take()

        reserve = reserve_of(plan)

        assert [line.request for line in reserve.lines] == ["from", "shot"]
        assert reserve.usd == pytest.approx(
            MAX_REDRAWS * (worst_of(plan, "from") + worst_of(plan, "shot"))
        )


class TestHowItShows:
    def shown(self, *requests: Json) -> tuple[Plan, JudgeReserve, RedrawReserve, list[Outcome]]:
        plan = plan_of(*requests)
        outcomes = priced(plan)
        fixes = judge_reserve(plan, shipped_estimator(), shipped_schemas())
        return plan, fixes, redraw_reserve(plan, outcomes), outcomes

    def test_the_text_has_a_line_for_the_redraws_beside_the_fixes(self) -> None:
        _, fixes, redraws, outcomes = self.shown(*stills("1K", "1K"))

        text = plan_text(outcomes, fixes, redraws)

        assert "judge fixes  up to 4 edits of 2 stills:" in text
        assert (
            f"redraws      up to 4 redraws of 2 requests: ${redraws.usd:g} in the worst case"
            in text
        )
        assert text.index("judge fixes") < text.index("redraws      up to")

    def test_the_total_counts_both_and_says_so(self) -> None:
        _, fixes, redraws, outcomes = self.shown(*stills("1K"))

        text = plan_text(outcomes, fixes, redraws)

        worst = totals_of(outcomes).worst_case_usd + fixes.usd + redraws.usd
        assert text.endswith(f"worst case ${worst:g} (judge fixes and redraws included)\n")

    def test_the_expected_total_does_not_move(self) -> None:
        _, fixes, redraws, outcomes = self.shown(*stills("1K", "4K"))

        kept = plan_text(outcomes, fixes, redraws).splitlines()[-1]
        before = plan_text(outcomes).splitlines()[-1]

        assert kept.split(", worst")[0] == before.split(", worst")[0]

    def test_the_total_names_only_the_reserve_there_is(self) -> None:
        totals = totals_of(priced(plan_of(*stills("1K"))))

        assert total_text(totals).endswith("\n")
        assert "included" not in total_text(totals)
        assert "(judge fixes included)" in total_text(totals, 0.5)
        assert "(redraws included)" in total_text(totals, 0.0, 0.5)
        assert "(judge fixes and redraws included)" in total_text(totals, 0.5, 0.5)

    def test_without_a_redraw_reserve_the_text_is_what_it_was(self) -> None:
        _, fixes, _, outcomes = self.shown(*stills("1K"))

        assert plan_text(outcomes, fixes) == plan_text(outcomes, fixes, RedrawReserve())
        assert "redraws" not in plan_text(outcomes, fixes)

    def test_the_notes_are_printed_under_the_line(self) -> None:
        reserve = RedrawReserve((), ("s1: its redraws cannot be priced (no price)",))

        assert plan_text([], None, reserve).startswith("  note: s1: its redraws cannot be priced")

    def test_json_carries_the_redraws_apart_from_the_fixes_and_the_priced_total(self) -> None:
        plan, fixes, redraws, outcomes = self.shown(*stills("1K"))

        document = plan_document("plan.json", outcomes, fixes, redraws)

        total = document["total"]
        assert isinstance(total, dict)
        worst = total["worst_case_usd"]
        assert total["redraws_usd"] == pytest.approx(2 * worst_of(plan, "s1"))
        assert total["judge_fixes_usd"] == pytest.approx(fixes.usd)
        assert total["worst_case_with_judge_fixes_usd"] == pytest.approx(worst + fixes.usd)
        assert total["worst_case_with_reserves_usd"] == pytest.approx(
            worst + fixes.usd + redraws.usd
        )
        assert document["redraws"] == {
            "redraws": 2,
            "usd": pytest.approx(2 * worst_of(plan, "s1")),
            "requests": [{"request": "s1", "redraws_left": 2, "redraw_usd": worst_of(plan, "s1")}],
            "notes": [],
        }

    def test_json_without_a_redraw_reserve_is_what_it_was(self) -> None:
        _, fixes, _, outcomes = self.shown(*stills("1K"))

        document = plan_document("plan.json", outcomes, fixes)

        total = document["total"]
        assert isinstance(total, dict)
        assert "redraws" not in document
        assert "redraws_usd" not in total
        assert total["worst_case_with_reserves_usd"] == pytest.approx(
            total["worst_case_with_judge_fixes_usd"]
        )

    def test_json_without_any_reserve_is_what_it_was(self) -> None:
        _, _, _, outcomes = self.shown(*stills("1K"))

        document = plan_document("plan.json", outcomes)

        total = document["total"]
        assert isinstance(total, dict)
        assert "worst_case_with_reserves_usd" not in total
