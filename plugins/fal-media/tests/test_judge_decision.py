"""What follows from an answer: pass, flag, a fix of a still or a redraw, rule by rule."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_judge_docs import (
    answer_of,
    failed,
    fixable,
    person,
    sheet_in,
    shows,
    still,
    take_answer_of,
    toy_plan,
)
from fal_motion_docs import framed_clip, start_and_end
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    Json,
    clip_from,
    parsed,
    plate,
    shot_payload,
    status_for,
)
from falkit.judge_decision import (
    MAX_FIXES,
    MAX_REDRAWS,
    QC_SEVERITY,
    Faults,
    FirstFrame,
    Standing,
    Verdict,
    decide,
    fixes_under_way,
    relip_offer,
    relip_verdict,
    standing_of,
    verdict_for,
)
from falkit.lip_offset import LipOffset, shipped_lip_sync

SCENE_CALL = Call("c-scene", PLATE, PIER, url=LINK)
SHOT_CALL = Call("c-shot", FROM_IMAGES, shot_payload(LINK))
SPENT = "its chain already holds 2 fixes, the most allowed"


def a_still(
    fixes_in_chain: int = 0,
    has_fix: bool = False,
    built_on_with_calls: tuple[str, ...] = (),
    redraws_in_chain: int = 0,
    is_redraw: bool = False,
    later: tuple[str, ...] = (),
) -> Standing:
    return Standing(
        "image", fixes_in_chain, has_fix, built_on_with_calls, redraws_in_chain, is_redraw, later
    )


def a_take(
    redraws_in_chain: int = 0,
    built_on_with_calls: tuple[str, ...] = (),
    later: tuple[str, ...] = (),
    first_frame: FirstFrame | None = None,
) -> Standing:
    return Standing(
        "video", 0, False, built_on_with_calls, redraws_in_chain, False, later, first_frame
    )


def spent_still(redraws_in_chain: int = 0) -> Standing:
    """A still that has had its two edits and may be drawn again."""
    return a_still(fixes_in_chain=MAX_FIXES, has_fix=True, redraws_in_chain=redraws_in_chain)


def spent_still_with(later: tuple[str, ...]) -> Standing:
    return a_still(fixes_in_chain=MAX_FIXES, has_fix=True, later=later)


def redrawn_still(held: int = 1) -> Standing:
    """A still that is itself a redraw, one of `held` in its chain."""
    return a_still(redraws_in_chain=held, is_redraw=True)


class TestWhatAFindingWeighsInTheQc:
    @pytest.mark.parametrize(
        ("weight", "severity"), [("critical", "blocker"), ("major", "issue"), ("minor", "fyi")]
    )
    def test_only_a_critical_question_blocks(self, weight: str, severity: str) -> None:
        assert QC_SEVERITY[weight] == severity

    def test_no_other_weight_has_a_qc_severity(self) -> None:
        assert set(QC_SEVERITY) == {"critical", "major", "minor"}

    @pytest.mark.parametrize(
        ("decision", "under_way"),
        [
            ("fix", True),
            ("redraw", True),
            ("relip", True),
            ("pass", False),
            ("flag", False),
            (None, False),
        ],
    )
    def test_only_a_fix_a_redraw_or_a_relip_puts_a_fix_under_way(
        self, decision: object, under_way: bool
    ) -> None:
        assert fixes_under_way(decision) is under_way


class TestFaultCounts:
    @pytest.mark.parametrize(
        "make",
        [
            lambda: Faults(-1),
            lambda: Faults(1, critical=-1),
            lambda: Faults(1, framing=-1),
            lambda: Faults(1, critical=2),
            lambda: Faults(1, inherited=2),
            lambda: Faults(0, bad_starts=1),
        ],
    )
    def test_counts_that_cannot_be_are_refused(self, make: object) -> None:
        with pytest.raises(ValueError, match=r"fault counts|no count of faults"):
            make()  # type: ignore[operator]


class TestRulesInOrder:
    def test_nothing_critical_or_major_failed_passes(self) -> None:
        assert decide(Faults(0), a_still()).decision == "pass"
        assert decide(Faults(0), a_take()).decision == "pass"

    def test_a_pass_stays_a_pass_whatever_the_standing(self) -> None:
        crowded = Standing("image", 9, True, ("shot",), 9, True, ("scene-redraw9",))

        assert decide(Faults(0), crowded).decision == "pass"

    def test_a_bad_start_alone_is_flagged_for_the_person(self) -> None:
        verdict = decide(Faults(1, bad_starts=1), a_take())

        assert verdict.decision == "flag"
        assert "never trimmed" in verdict.why

    def test_a_bad_start_is_flagged_before_any_still_rule_looks_at_it(self) -> None:
        assert decide(Faults(1, bad_starts=1), a_still()).decision == "flag"

    def test_a_bad_start_with_a_critical_fault_beside_it_is_redrawn(self) -> None:
        assert decide(Faults(2, critical=1, bad_starts=1), a_take()).decision == "redraw"

    def test_a_bad_start_with_a_major_fault_beside_it_stays_flagged(self) -> None:
        assert decide(Faults(2, bad_starts=1), a_take()).decision == "flag"

    def test_a_still_with_a_fault_and_an_edit_to_spend_is_fixed(self) -> None:
        assert decide(Faults(1), a_still()).decision == "fix"

    def test_the_number_of_faults_does_not_change_the_decision(self) -> None:
        assert decide(Faults(5, critical=2), a_still()).decision == "fix"

    def test_the_second_edit_is_still_allowed(self) -> None:
        assert decide(Faults(1), a_still(fixes_in_chain=MAX_FIXES - 1)).decision == "fix"

    @pytest.mark.parametrize("held", [MAX_FIXES, MAX_FIXES + 1])
    def test_a_still_whose_edits_are_spent_is_drawn_again(self, held: int) -> None:
        verdict = decide(Faults(1), a_still(fixes_in_chain=held, has_fix=True))

        assert verdict.decision == "redraw"
        assert f"its {held} fixes spent" in verdict.why

    def test_a_still_that_is_itself_a_redraw_gets_no_edit_and_is_drawn_again(self) -> None:
        verdict = decide(Faults(1), redrawn_still(held=1))

        assert verdict.decision == "redraw"
        assert "gets no edits" in verdict.why

    def test_a_redrawn_still_is_never_fixed_though_no_fix_was_ever_spent(self) -> None:
        assert decide(Faults(1), a_still(fixes_in_chain=0, is_redraw=True)).decision == "redraw"

    def test_the_budgets_are_the_chosen_ones(self) -> None:
        assert (MAX_FIXES, MAX_REDRAWS) == (2, 2)

    def test_a_fix_of_this_picture_in_the_plan_flags_it_instead_of_a_redraw(self) -> None:
        verdict = decide(Faults(1), a_still(has_fix=True))

        assert verdict.decision == "flag"
        assert "judge that one" in verdict.why

    def test_a_taker_with_a_call_flags_a_picture_with_edits_left_and_names_it(self) -> None:
        verdict = decide(Faults(1), a_still(built_on_with_calls=("shot", "shot2")))

        assert verdict.decision == "flag"
        assert "shot, shot2 already took this picture and has a call" in verdict.why

    def test_a_take_with_a_critical_fault_is_redrawn(self) -> None:
        verdict = decide(Faults(1, critical=1), a_take())

        assert verdict.decision == "redraw"
        assert "redraw 1 of 2" in verdict.why

    def test_a_take_with_only_major_faults_is_flagged_so_a_freeze_alone_is_never_redrawn(
        self,
    ) -> None:
        verdict = decide(Faults(2), a_take())

        assert verdict.decision == "flag"
        assert "only for a critical fault" in verdict.why

    def test_a_take_is_never_edited(self) -> None:
        assert decide(Faults(1, critical=1), a_take()).decision != "fix"


class TestRestageAfterAFailedRedraw:
    def test_a_failed_first_redraw_is_drawn_again_with_a_restage_recommended(self) -> None:
        standing = replace(redrawn_still(held=1), root="plate")

        verdict = decide(Faults(1), standing)

        assert verdict.decision == "redraw"
        assert "a restage is likelier to pass" in verdict.why
        assert '"redraws": "plate"' in verdict.why
        assert "19%" in verdict.why

    def test_the_first_redraw_of_an_original_carries_no_restage_advice(self) -> None:
        assert "restage" not in decide(Faults(1, critical=1), a_take()).why

    def test_a_chain_at_the_cap_names_the_restage_in_its_flag(self) -> None:
        verdict = decide(Faults(1), replace(redrawn_still(held=MAX_REDRAWS), root="plate"))

        assert verdict.decision == "flag"
        assert '"redraws": "plate"' in verdict.why


class TestRedrawsLeft:
    def test_the_second_redraw_is_made(self) -> None:
        verdict = decide(Faults(1, critical=1), a_take(redraws_in_chain=1))

        assert verdict.decision == "redraw"
        assert "redraw 2 of 2" in verdict.why

    @pytest.mark.parametrize("held", [MAX_REDRAWS, MAX_REDRAWS + 1])
    def test_a_third_redraw_is_never_made_of_a_take(self, held: int) -> None:
        verdict = decide(Faults(1, critical=1), a_take(redraws_in_chain=held))

        assert verdict.decision == "flag"
        assert f"already holds {held} redraws" in verdict.why

    def test_a_third_redraw_is_never_made_of_a_still(self) -> None:
        assert decide(Faults(1), spent_still(redraws_in_chain=MAX_REDRAWS)).decision == "flag"
        assert decide(Faults(1), redrawn_still(held=MAX_REDRAWS)).decision == "flag"

    def test_a_redraw_is_counted_per_chain_whatever_fixes_came_before_it(self) -> None:
        assert decide(Faults(1), spent_still(redraws_in_chain=1)).decision == "redraw"
        assert decide(Faults(1), spent_still(redraws_in_chain=MAX_REDRAWS)).decision == "flag"

    def test_a_request_with_a_call_on_its_output_is_not_drawn_again_under_it(self) -> None:
        verdict = decide(Faults(1, critical=1), a_take(built_on_with_calls=("tail",)))

        assert verdict.decision == "flag"
        assert "tail already took this output and has a call" in verdict.why

    def test_a_still_that_a_request_with_a_call_took_is_flagged_though_its_edits_are_spent(
        self,
    ) -> None:
        verdict = decide(Faults(1), Standing("image", MAX_FIXES, True, ("shot",)))

        assert verdict.decision == "flag"

    def test_a_redraw_that_stands_already_after_the_judged_request_is_flagged(self) -> None:
        verdict = decide(Faults(1, critical=1), a_take(later=("shot-redraw1",)))

        assert verdict.decision == "flag"
        assert "shot-redraw1 already stands after it" in verdict.why


class TestARequestThatWasReplaced:
    def test_a_still_with_a_redraw_after_it_is_not_edited(self) -> None:
        verdict = decide(Faults(1), a_still(later=("scene-redraw1",)))

        assert verdict.decision == "flag"
        assert "scene-redraw1 already stands after it; judge that one" in verdict.why

    def test_nor_is_it_drawn_again(self) -> None:
        verdict = decide(Faults(1), spent_still_with(later=("scene-redraw1",)))

        assert verdict.decision == "flag"
        assert "scene-redraw1 already stands after it" in verdict.why

    def test_a_still_with_a_fix_after_it_names_the_fix(self) -> None:
        verdict = decide(Faults(1), a_still(has_fix=True, later=("scene-fix1",)))

        assert verdict.decision == "flag"
        assert "a fix of this picture is already in the plan" in verdict.why


class TestFaultsOfAFirstFrame:
    def inherited(self, blocker: str | None, found: int = 1, acting: int = 1) -> Verdict:
        faults = Faults(acting, critical=acting, inherited=found)
        return decide(faults, a_take(first_frame=FirstFrame("from", blocker)))

    def test_a_fault_the_first_frame_shows_is_redrawn_after_its_frame_is_fixed(self) -> None:
        verdict = self.inherited(None)

        assert verdict.decision == "redraw"
        assert "after a fix of its first frame" in verdict.why

    def test_a_frame_with_no_edits_left_flags_the_take(self) -> None:
        verdict = self.inherited(SPENT)

        assert verdict.decision == "flag"
        assert "its first frame from shows the fault too, and cannot be fixed first" in verdict.why

    def test_a_take_with_no_picture_for_a_first_frame_is_flagged_when_it_shows_the_fault(
        self,
    ) -> None:
        verdict = decide(Faults(1, critical=1, inherited=1), a_take(first_frame=None))

        assert verdict.decision == "flag"
        assert "not a picture that this plan makes" in verdict.why

    def test_a_blocked_frame_does_not_matter_when_no_fault_comes_from_it(self) -> None:
        faults = Faults(2, critical=2, inherited=0)

        assert decide(faults, a_take(first_frame=FirstFrame("from", SPENT))).decision == "redraw"

    def test_some_faults_from_the_frame_and_some_not_still_need_the_frame_fixed(self) -> None:
        assert self.inherited(SPENT, found=1, acting=2).decision == "flag"
        assert self.inherited(None, found=1, acting=2).decision == "redraw"

    def test_all_faults_from_the_frame_are_the_same_case(self) -> None:
        assert self.inherited(None, found=3, acting=3).decision == "redraw"
        assert self.inherited(SPENT, found=3, acting=3).decision == "flag"


class TestFramingFailedOnAFrame:
    def test_it_goes_straight_to_a_redraw_with_edits_left(self) -> None:
        verdict = decide(Faults(1, framing=1), a_still())

        assert verdict.decision == "redraw"
        assert "an edit cannot mend" in verdict.why

    def test_the_other_faults_of_the_frame_make_no_difference(self) -> None:
        assert decide(Faults(2, critical=1, framing=1), a_still()).decision == "redraw"

    def test_a_frame_is_drawn_again_from_the_second_redraw_too(self) -> None:
        assert decide(Faults(1, framing=1), redrawn_still(held=1)).decision == "redraw"

    def test_with_no_redraws_left_the_frame_is_flagged_and_not_edited(self) -> None:
        verdict = decide(Faults(1, framing=1), a_still(redraws_in_chain=MAX_REDRAWS))

        assert verdict.decision == "flag"
        assert "already holds 2 redraws" in verdict.why

    def test_a_take_with_a_call_on_the_frame_flags_it(self) -> None:
        assert decide(Faults(1, framing=1), a_still(built_on_with_calls=("shot",))).decision == (
            "flag"
        )

    def test_other_faults_of_a_frame_keep_to_the_edit_rule(self) -> None:
        assert decide(Faults(1, critical=1), a_still()).decision == "fix"

    def test_a_take_is_not_judged_by_its_framing(self) -> None:
        assert decide(Faults(1, framing=1), a_take()).decision == "flag"


def laid(*requests: Json) -> Json:
    return toy_plan(*requests)


def verdict_in(requests: tuple[Json, ...], judged: str, *calls: Call, take: bool = False) -> str:
    document = laid(*requests)
    sheet = sheet_in(document, judged)
    answer = (take_answer_of if take else answer_of)(sheet, anatomy=fixable())
    return verdict_for(answer, status_for(parsed(document), *calls)).decision


def framing_verdict(requests: tuple[Json, ...], judged: str, **more: Json) -> str:
    """The decision when only the framing (and what `more` adds) failed on the request judged."""
    document = laid(*requests)
    answer = answer_of(
        sheet_in(document, judged),
        framing=fixable("frame 1: a wide shot, the face is small"),
        **more,
    )
    return verdict_for(answer, status_for(parsed(document))).decision


def still_with_shows(step_id: str = "scene", **changes: object) -> Json:
    return still(step_id, shows=shows(people=[person()]), **changes)


def severity_of(document: Json, judged: str, key: str) -> str | None:
    return {q.key: q.severity for q in sheet_in(document, judged).questions}[key]


class TestFramingByWhereThePictureIsUsed:
    def frames(self) -> tuple[Json, Json]:
        first, last = start_and_end()
        return (
            still_with_shows("from", input=first["input"]),
            still_with_shows("to", input=last["input"]),
        )

    def test_the_first_frame_of_a_take_is_asked_framing_as_major(self) -> None:
        first, _ = self.frames()

        assert severity_of(laid(first, framed_clip(first="from")), "from", "framing") == "major"

    def test_the_last_frame_of_a_take_is_asked_framing_as_major(self) -> None:
        _, last = self.frames()

        assert severity_of(laid(last, framed_clip(last="to")), "to", "framing") == "major"

    def test_a_failed_framing_of_a_first_frame_is_redrawn_though_edits_are_left(self) -> None:
        first, _ = self.frames()

        assert framing_verdict((first, framed_clip(first="from")), "from") == "redraw"

    def test_a_failed_framing_of_a_last_frame_is_redrawn(self) -> None:
        _, last = self.frames()

        assert framing_verdict((last, framed_clip(last="to")), "to") == "redraw"

    def test_a_plate_keeps_framing_a_minor_question_and_the_fault_passes(self) -> None:
        plain = still_with_shows()
        requests = (plain, clip_from("scene"))

        assert severity_of(laid(*requests), "scene", "framing") == "minor"
        assert framing_verdict(requests, "scene") == "pass"

    def test_a_failed_framing_with_an_anatomy_fault_is_a_redraw_too(self) -> None:
        first, _ = self.frames()

        verdict = framing_verdict(
            (first, framed_clip(first="from")), "from", anatomy=fixable("frame 1: six fingers")
        )

        assert verdict == "redraw"

    def test_a_failed_framing_with_the_redraws_spent_is_flagged(self) -> None:
        first, _ = self.frames()
        chain = (
            first,
            {**first, "id": "from-redraw1", "redraws": "from"},
            {**first, "id": "from-redraw2", "redraws": "from"},
            framed_clip(first="from-redraw2"),
        )

        assert framing_verdict(chain, "from-redraw2") == "flag"

    def test_a_still_no_take_starts_from_is_asked_framing_as_a_plate(self) -> None:
        document = laid(still_with_shows(), still_with_shows("other"))

        assert severity_of(document, "scene", "framing") == "minor"

    def test_a_take_is_asked_framing_as_before(self) -> None:
        first, _ = self.frames()

        assert severity_of(laid(first, framed_clip(first="from")), "shot", "framing") == "minor"


class TestTheDecisionInAPlan:
    def test_a_fresh_still_with_a_fault_is_fixed(self) -> None:
        assert verdict_in((still_with_shows(),), "scene", SCENE_CALL) == "fix"

    def test_a_fault_of_a_minor_question_alone_passes(self) -> None:
        document = laid(still_with_shows())
        answer = answer_of(sheet_in(document, "scene"), framing=failed())

        assert verdict_for(answer, status_for(parsed(document), SCENE_CALL)).decision == "pass"

    def test_a_still_a_take_was_made_from_is_flagged_once_that_take_has_a_call(self) -> None:
        requests = (still_with_shows(), clip_from("scene"))

        assert verdict_in(requests, "scene", SCENE_CALL) == "fix"
        assert verdict_in(requests, "scene", SCENE_CALL, SHOT_CALL) == "flag"

    def test_a_take_with_a_critical_fault_is_redrawn(self) -> None:
        requests = (plate(id="scene"), clip_from("scene", shows=shows(people=[person()])))

        assert verdict_in(requests, "shot", SCENE_CALL, SHOT_CALL, take=True) == "redraw"

    def test_the_standing_reads_the_plan_and_the_ledger(self) -> None:
        plan = parsed(laid(plate(id="scene"), clip_from("scene")))
        scene = plan.step("scene")
        assert scene is not None

        found = standing_of(status_for(plan, SCENE_CALL, SHOT_CALL), scene)

        assert found == Standing("image", 0, False, ("shot",), root="scene")


PASSED = Verdict("pass", "no critical or major question failed")
RULES = shipped_lip_sync()


def read(ms: int, peak: float = 0.8) -> LipOffset:
    return LipOffset(True, ms, peak, "Mara")


class TestTheRelipOffer:
    """Offered on a take that passed, for a readable offset outside +90/-185 ms (BT.1359-1)."""

    @pytest.mark.parametrize("ms", [100, -190, 300, -300])
    def test_an_offset_past_the_widest_band_is_offered(self, ms: int) -> None:
        offer = relip_offer(PASSED, "video", read(ms), RULES)

        assert offer is not None
        assert (offer.ms, offer.peak, offer.person) == (ms, 0.8, "Mara")
        assert (offer.band.lead_ms, offer.band.lag_ms) == (90, 185)

    @pytest.mark.parametrize("ms", [90, -185, 60, -150, 0])
    def test_an_offset_inside_a_band_is_not_offered(self, ms: int) -> None:
        assert relip_offer(PASSED, "video", read(ms), RULES) is None

    def test_an_offset_that_cannot_tell_is_never_offered(self) -> None:
        assert relip_offer(PASSED, "video", LipOffset(False, person="Mara"), RULES) is None

    def test_no_reading_offers_nothing(self) -> None:
        assert relip_offer(PASSED, "video", None, RULES) is None

    def test_a_mouth_that_does_not_follow_is_offered_with_no_offset(self) -> None:
        stuck = LipOffset(False, peak=0.09, person="Mara", follows=False)

        offer = relip_offer(PASSED, "video", stuck, RULES)

        assert offer is not None
        assert (offer.ms, offer.peak) == (None, 0.09)
        assert offer.describe() == (
            "the mouth does not follow the speech within 300 ms either way for Mara (peak 0.09)"
        )
        assert relip_offer(Verdict("flag", "a fault"), "video", stuck, RULES) is None

    @pytest.mark.parametrize("decision", ["flag", "redraw", "fix"])
    def test_a_take_whose_picture_failed_is_not_offered(self, decision: str) -> None:
        verdict = Verdict(decision, "a fault")  # type: ignore[arg-type]

        assert relip_offer(verdict, "video", read(240), RULES) is None

    def test_a_still_is_never_offered(self) -> None:
        assert relip_offer(PASSED, "image", read(240), RULES) is None

    @pytest.mark.parametrize(
        ("ms", "words"),
        [(240, "+240 ms (the sound first) for Mara"), (-200, "-200 ms (the sound late) for Mara")],
    )
    def test_the_offer_says_which_way_and_by_how_much(self, ms: int, words: str) -> None:
        offer = relip_offer(PASSED, "video", read(ms), RULES)

        assert offer is not None
        assert (
            offer.describe()
            == f"the lip offset is {words}, outside the acceptable band +90/-185 ms"
        )


class TestTheRelipDecision:
    def test_the_user_s_yes_makes_it_a_relip(self) -> None:
        offer = relip_offer(PASSED, "video", read(240), RULES)
        assert offer is not None

        found = relip_verdict(offer, "user")

        assert found is not None
        assert found.decision == "relip"
        assert "the person said yes to a relip" in found.why
        assert "+240 ms" in found.why

    @pytest.mark.parametrize("by", ["agent", "judge", "", "User"])
    def test_no_one_else_decides_it(self, by: str) -> None:
        offer = relip_offer(PASSED, "video", read(240), RULES)
        assert offer is not None

        assert relip_verdict(offer, by) is None

    def test_the_judge_s_rules_never_decide_a_relip(self) -> None:
        decisions = {
            decide(Faults(acting, critical), standing).decision
            for acting, critical in ((0, 0), (1, 0), (1, 1))
            for standing in (a_take(), a_still(), spent_still(), redrawn_still())
        }

        assert "relip" not in decisions
