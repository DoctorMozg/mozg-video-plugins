"""The money kept for the judge's fixes: which stills may get an edit, its price, how it shows."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_plan_docs import Json, clip_from, plate, shipped_estimator, shipped_schemas, voice
from fal_reserve_docs import fix_of, plan_of, redraw_of, stills
from falkit.estimate import Estimate
from falkit.estimate_cli import price_plan
from falkit.estimate_judge import judge_reserve
from falkit.estimate_render import plan_document, plan_text, total_text, totals_of
from falkit.estimate_reserve import JudgeReserve, ReserveLine
from falkit.judge_decision import MAX_FIXES
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.models import UnpricedError
from falkit.plan_model import Plan

# fal-ai/nano-banana-pro/edit: $0.15 an image at 1K and 2K, $0.30 at 4K; the worst case adds 5 %.
EDIT_1K = 0.1575
EDIT_4K = 0.315


def reserve_of(plan: Plan) -> JudgeReserve:
    return judge_reserve(plan, shipped_estimator(), shipped_schemas())


class TestWhichStillsGetARoom:
    def test_a_still_with_no_fix_may_get_two_edits(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K")))

        assert reserve.lines == (ReserveLine("s1", MAX_FIXES, EDIT_1K),)
        assert reserve.edits == 2
        assert reserve.usd == pytest.approx(2 * EDIT_1K)

    def test_a_fix_already_in_the_plan_takes_one_edit_off(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), fix_of("s1", 1)))

        assert reserve.lines == (ReserveLine("s1", 1, EDIT_1K),)

    def test_a_chain_with_both_fixes_has_nothing_left(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), fix_of("s1", 1), fix_of("scene-fix1", 2)))

        assert reserve.lines == ()
        assert reserve.usd == 0

    def test_a_fix_is_not_given_a_room_of_its_own(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), fix_of("s1", 1)))

        assert [line.request for line in reserve.lines] == ["s1"]

    def test_a_chain_that_was_drawn_again_may_not_be_edited_any_more(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), redraw_of("s1", 1)))

        assert reserve.lines == ()

    def test_a_redraw_after_one_fix_leaves_no_edit_in_the_reserve_either(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K"), fix_of("s1", 1), redraw_of("s1", 1)))

        assert reserve == JudgeReserve()

    def test_a_chain_without_a_redraw_beside_one_with_keeps_its_room(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K", "1K"), redraw_of("s1", 1)))

        assert [line.request for line in reserve.lines] == ["s2"]

    def test_requests_that_make_no_picture_get_none(self) -> None:
        reserve = reserve_of(plan_of(plate(id="p"), clip_from("p"), voice()))

        assert [line.request for line in reserve.lines] == ["p"]

    def test_a_plan_without_pictures_keeps_nothing(self) -> None:
        reserve = reserve_of(plan_of(voice()))

        assert reserve == JudgeReserve()
        assert reserve.usd == 0

    def test_every_still_gets_its_own_line(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K", "1K", "1K")))

        assert [line.request for line in reserve.lines] == ["s1", "s2", "s3"]
        assert reserve.edits == 3 * MAX_FIXES


class TestThePriceOfOneEdit:
    def test_it_follows_the_size_the_still_is_drawn_at(self) -> None:
        reserve = reserve_of(plan_of(*stills("1K", "4K")))

        assert [line.edit_usd for line in reserve.lines] == [EDIT_1K, EDIT_4K]

    def test_a_still_with_no_size_is_priced_at_the_default(self) -> None:
        assert reserve_of(plan_of(*stills(None))).lines[0].edit_usd == EDIT_1K

    def test_the_worst_case_of_one_edit_is_the_unit(self) -> None:
        reserve = reserve_of(plan_of(*stills("4K")))
        expected = shipped_estimator().estimate(EDIT_ENDPOINT, {"prompt": "x", "resolution": "4K"})

        assert reserve.lines[0].edit_usd == expected.worst_case_usd


class FailingPricer:
    def estimate(self, endpoint: str, payload: Mapping[str, object]) -> Estimate:
        raise UnpricedError(f"{endpoint} has no price")


class TestWhenTheEditHasNoPrice:
    def test_the_still_is_left_out_and_the_reason_is_a_note(self) -> None:
        reserve = judge_reserve(plan_of(*stills("1K")), FailingPricer(), shipped_schemas())

        assert reserve.lines == ()
        assert reserve.notes == (f"s1: its fixes cannot be priced ({EDIT_ENDPOINT} has no price)",)


class TestHowItShows:
    def priced(self, *requests: Json) -> tuple[Plan, JudgeReserve]:
        plan = plan_of(*requests)
        return plan, reserve_of(plan)

    def test_the_text_has_a_line_for_the_reserve_and_the_total_counts_it(self) -> None:
        plan, reserve = self.priced(*stills("1K", "4K"))
        outcomes = price_plan(plan, shipped_estimator(), shipped_schemas())

        shown = plan_text(outcomes, reserve)

        assert "judge fixes  up to 4 edits of 2 stills: $0.945 in the worst case\n" in shown
        worst = totals_of(outcomes).worst_case_usd + reserve.usd
        assert shown.endswith(f"worst case ${worst:g} (judge fixes included)\n")

    def test_the_expected_total_does_not_move(self) -> None:
        plan, reserve = self.priced(*stills("1K", "4K"))
        outcomes = price_plan(plan, shipped_estimator(), shipped_schemas())

        kept = plan_text(outcomes, reserve).splitlines()[-1]
        before = plan_text(outcomes).splitlines()[-1]

        assert kept.split(", worst")[0] == before.split(", worst")[0]

    def test_without_a_reserve_the_text_is_what_it_was(self) -> None:
        plan, _ = self.priced(*stills("1K"))
        outcomes = price_plan(plan, shipped_estimator(), shipped_schemas())

        assert plan_text(outcomes) == plan_text(outcomes, JudgeReserve())
        assert "judge fixes" not in plan_text(outcomes)

    def test_the_total_line_names_the_reserve_only_when_there_is_one(self) -> None:
        outcomes = price_plan(plan_of(*stills("1K")), shipped_estimator(), shipped_schemas())
        totals = totals_of(outcomes)

        assert "judge fixes" not in total_text(totals)
        assert "judge fixes" not in total_text(totals, 0.0)
        assert "(judge fixes included)" in total_text(totals, 0.5)

    def test_the_notes_are_printed_under_the_reserve(self) -> None:
        reserve = JudgeReserve((), ("s1: its fixes cannot be priced (no price)",))

        assert plan_text([], reserve).startswith("  note: s1: its fixes cannot be priced")

    def test_json_carries_the_reserve_apart_from_the_priced_total(self) -> None:
        plan, reserve = self.priced(*stills("1K"))
        outcomes = price_plan(plan, shipped_estimator(), shipped_schemas())

        document = plan_document("plan.json", outcomes, reserve)

        total = document["total"]
        assert isinstance(total, dict)
        assert total["judge_fixes_usd"] == pytest.approx(2 * EDIT_1K)
        assert total["worst_case_with_judge_fixes_usd"] == pytest.approx(
            total["worst_case_usd"] + 2 * EDIT_1K
        )
        assert document["judge_fixes"] == {
            "edits": 2,
            "usd": pytest.approx(2 * EDIT_1K),
            "stills": [{"request": "s1", "edits_left": 2, "edit_usd": EDIT_1K}],
            "notes": [],
        }

    def test_json_without_a_reserve_is_what_it_was(self) -> None:
        plan, _ = self.priced(*stills("1K"))
        outcomes = price_plan(plan, shipped_estimator(), shipped_schemas())

        document = plan_document("plan.json", outcomes)

        assert "judge_fixes" not in document
        total = document["total"]
        assert isinstance(total, dict)
        assert "judge_fixes_usd" not in total
