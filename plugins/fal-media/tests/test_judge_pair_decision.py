"""Where the faults of a pair go, and whether that take is drawn again or blocks for the person."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_ledger_docs import OTHER_SHA, SHA, make_entry
from fal_motion_docs import scan_of
from fal_plan_docs import Json, parsed, plan, request
from falkit import judge_pair_decision
from falkit.judge_files import JudgedFile
from falkit.judge_pair_decision import PairStanding, decide_pair, fault_side, redraw_sentences
from falkit.judge_pair_record import PairAnswer, check_pair_answer
from falkit.judge_pair_sheet import PairSheet, ShownTake, build_pair_sheet
from falkit.judge_pairs import pair_of
from falkit.judge_standing import Standing

OUT: Json = {
    "id": "j1",
    "with": "b",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["a torn sleeve.", "the rope in his right hand"],
}
IN: Json = OUT | {"with": "a", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}
SAYS = "A: two people, one rope; B: two people, one rope"
SLIPPED = {
    "result": "fail",
    "evidence": "A2: the rope in his right hand; B1: in his left",
    "fix": "The rope stays in his right hand",
    "frames": ["A2", "B1"],
}
RECLOTHED = {
    "result": "fail",
    "evidence": "A2: a grey coat; B1: a blue coat",
    "fix": "He wears the grey coat.",
    "frames": ["A2", "B1"],
}
JUMP = {"result": "fail", "evidence": "B1 starts a new step", "frames": ["B1"]}
FREE = Standing("video", 0, False, ())
SPENT = replace(FREE, redraws_in_chain=2, is_redraw=True)
TAKEN = replace(FREE, built_on_with_calls=("c",))


@pytest.fixture
def sheet(tmp_path: Path) -> PairSheet:
    found = parsed(
        plan(request(id="a", joins=[OUT]), request(id="b", joins=[IN]), contract_version="0.7.0")
    )
    shown = []
    for name, sha in (("a", SHA), ("b", OTHER_SHA)):
        path = tmp_path / f"{name}-t1.mp4"
        path.write_bytes(name.encode())
        step = found.step(name)
        assert step is not None
        judged = JudgedFile(path, sha, "video", make_entry(tool_use_id=f"toolu_{name}"), 1)
        shown.append(ShownTake(judged, scan_of(72), step, ()))
    earlier, later = shown
    return build_pair_sheet(pair_of(found, "j1"), earlier, later)


def answered(sheet: PairSheet, **changes: object) -> PairAnswer:
    """P1 counts is critical on a cut, P2 to P6 are major and P7 matching_action is minor."""
    answers = {question.id: {"result": "pass", "evidence": SAYS} for question in sheet.questions}
    document = {"answers": answers | changes, "summary": "The rope changes hands."}
    return check_pair_answer(sheet, document)


def on(answer: PairAnswer, standing: PairStanding, refusal: str | None = None) -> str:
    verdict = decide_pair(answer, standing, redraws_on=True, refusal=refusal)
    return f"{verdict.decision} {verdict.fault_to} {verdict.blocker}: {verdict.why}"


class TestWhichTake:
    def test_the_faults_go_to_the_later_take_so_what_was_accepted_earlier_is_kept(
        self, sheet: PairSheet
    ) -> None:
        assert fault_side(answered(sheet, P3=SLIPPED), frozenset()) == ("later", ())

    def test_they_go_to_the_earlier_take_when_its_own_record_holds_a_fault_of_that_kind(
        self, sheet: PairSheet
    ) -> None:
        answer = answered(sheet, P2=RECLOTHED, P3=SLIPPED)

        side = fault_side(answer, frozenset({"wardrobe", "anatomy"}))

        assert side == ("earlier", ("wardrobe",))

    def test_a_fault_of_another_kind_in_the_earlier_record_leaves_them_with_the_later(
        self, sheet: PairSheet
    ) -> None:
        assert fault_side(answered(sheet, P3=SLIPPED), frozenset({"wardrobe"}))[0] == "later"

    def test_a_minor_fault_of_that_kind_does_not_move_them(self, sheet: PairSheet) -> None:
        answer = answered(sheet, P3=SLIPPED, P7=JUMP)

        assert fault_side(answer, frozenset({"continuity"})) == ("earlier", ("continuity",))
        assert fault_side(answered(sheet, P7=JUMP), frozenset({"continuity"}))[0] == "later"


class TestWithRedrawsOff:
    def test_the_switch_is_off_so_a_fault_is_flagged_for_the_person_and_blocks_nothing(
        self, sheet: PairSheet
    ) -> None:
        verdict = decide_pair(answered(sheet, P3=SLIPPED), PairStanding(FREE, FREE))

        assert (verdict.decision, verdict.fault_to, verdict.blocker) == ("flag", "later", False)
        assert verdict.why == (
            "the faults go to the later take b; pair redraws stay off until the labelled pairs "
            "are measured, so the faults are for the person"
        )

    def test_a_flag_off_the_switch_still_names_the_earlier_take_it_goes_to(
        self, sheet: PairSheet
    ) -> None:
        standing = PairStanding(FREE, FREE, frozenset({"wardrobe"}))

        verdict = decide_pair(answered(sheet, P2=RECLOTHED), standing)

        assert (verdict.decision, verdict.fault_to) == ("flag", "earlier")
        assert verdict.why.startswith(
            "the faults go to the earlier take a, whose own record holds wardrobe faults too; "
        )

    def test_the_switch_is_read_when_the_pair_is_decided(
        self, sheet: PairSheet, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(judge_pair_decision, "PAIR_REDRAWS_ON", True)

        verdict = decide_pair(answered(sheet, P3=SLIPPED), PairStanding(FREE, FREE))

        assert verdict.decision == "redraw"

    @pytest.mark.parametrize("redraws_on", [False, True])
    def test_no_critical_or_major_fault_passes_with_the_switch_either_way(
        self, sheet: PairSheet, redraws_on: bool
    ) -> None:
        unseen = {"result": "unverified", "evidence": "B: his hands are out of the frame"}
        answer = answered(sheet, P3=unseen, P7=JUMP)

        verdict = decide_pair(answer, PairStanding(SPENT, SPENT), redraws_on=redraws_on)

        assert (verdict.decision, verdict.why) == (
            "pass",
            "no critical or major pair question failed",
        )


class TestWithRedrawsOn:
    @pytest.mark.parametrize("fault", ["P1", "P3"], ids=["critical", "major"])
    def test_a_critical_or_major_fault_draws_the_later_take_again(
        self, sheet: PairSheet, fault: str
    ) -> None:
        said = on(answered(sheet, **{fault: SLIPPED}), PairStanding(SPENT, FREE))

        assert said == (
            "redraw later False: the faults go to the later take b, drawn again with what must "
            "carry across (redraw 1 of 2)"
        )

    def test_the_earlier_take_is_drawn_again_when_the_faults_go_to_it(
        self, sheet: PairSheet
    ) -> None:
        standing = PairStanding(replace(FREE, redraws_in_chain=1), SPENT, frozenset({"wardrobe"}))

        said = on(answered(sheet, P2=RECLOTHED), standing)

        assert said.startswith("redraw earlier False: the faults go to the earlier take a, whose")
        assert said.endswith("(redraw 2 of 2)")

    @pytest.mark.parametrize(
        ("standing", "why"),
        [
            (SPENT, "its chain already holds 2 redraws, the most allowed"),
            (TAKEN, "c already took this output and has a call, so it is kept"),
            (replace(FREE, later=("b-redraw1",)), "b-redraw1 already stands after it"),
        ],
        ids=["spent", "taken", "replaced"],
    )
    def test_a_take_that_cannot_be_drawn_again_makes_the_pair_a_blocker(
        self, sheet: PairSheet, standing: Standing, why: str
    ) -> None:
        said = on(answered(sheet, P3=SLIPPED), PairStanding(FREE, standing))

        assert said.startswith("flag later True: the faults go to the later take b, and no redraw")
        assert f"can be made ({why}" in said
        assert said.endswith("so the pair is a blocker for the person")

    def test_a_plan_edit_that_was_refused_makes_the_pair_a_blocker(self, sheet: PairSheet) -> None:
        said = on(answered(sheet, P3=SLIPPED), PairStanding(FREE, FREE), "b-redraw1 is taken")

        assert said == (
            "flag later True: the faults go to the later take b, and no redraw can be made "
            "(b-redraw1 is taken), so the pair is a blocker for the person"
        )

    def test_only_the_standing_of_the_take_at_fault_counts(self, sheet: PairSheet) -> None:
        said = on(answered(sheet, P3=SLIPPED), PairStanding(SPENT, FREE, frozenset({"light"})))

        assert said.startswith("redraw later False")

    def test_what_is_no_checked_answer_is_refused(self) -> None:
        with pytest.raises(ValueError, match="answer must be a PairAnswer"):
            decide_pair({"answers": {}}, PairStanding(FREE, FREE))  # type: ignore[arg-type]


class TestWhatTheRedrawSays:
    def test_the_carried_states_come_first_from_the_start_of_the_later_shot(
        self, sheet: PairSheet
    ) -> None:
        hinted = JUMP | {"fix": "He keeps walking."}
        answer = answered(sheet, P2=RECLOTHED, P3=SLIPPED, P7=hinted)

        assert redraw_sentences(answer, "later") == (
            "From the start of the shot: a torn sleeve; the rope in his right hand.",
            "He wears the grey coat.",
            "The rope stays in his right hand.",
        )

    def test_the_earlier_shot_holds_them_by_its_end(self, sheet: PairSheet) -> None:
        sentences = redraw_sentences(answered(sheet, P3=SLIPPED), "earlier")

        assert sentences[0] == "By the end of the shot: a torn sleeve; the rope in his right hand."

    def test_a_joint_that_carries_nothing_gives_the_fixes_alone(self, sheet: PairSheet) -> None:
        bare = replace(sheet.pair.joint.before, carried=None)
        pair = replace(sheet.pair, joint=replace(sheet.pair.joint, before=bare))
        answer = answered(replace(sheet, pair=pair), P3=SLIPPED)

        assert redraw_sentences(answer, "later") == ("The rope stays in his right hand.",)
