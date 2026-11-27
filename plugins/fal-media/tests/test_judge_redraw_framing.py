"""A framing fault the first frame shows: the frame is drawn again, as an edit keeps its camera."""

from __future__ import annotations

import pytest
from fal_judge_docs import toy_plan
from fal_plan_docs import LINK, Call, parsed, status_for
from fal_redraw_docs import (
    CALM,
    FRAME_CALL,
    SENTENCE,
    TAKE_CALL,
    correction,
    fault,
    fix_of,
    framing_acts_on_takes,
    framing_by_tag_acts_on_takes,
    holder,
    ids_in,
    redraw_for,
    redraw_request,
    request_in,
    scene,
    take_of,
)
from falkit.judge_decision import Faults, FirstFrame, Standing, decide, standing_of
from falkit.judge_questions import JudgeQuestions
from falkit.judge_redraw import RedrawEdit
from falkit.judge_redraw_prompt import amend_prompt
from falkit.ledger_cli_write import Refusal

FRAME_PROMPT = "Mara on the pier at dawn"
CLOSE = "The camera is close: the face and shoulders fill the frame."
FRAMING = fault(CLOSE, in_first_frame=True)
OTHER_CALL = Call(
    "c-other",
    TAKE_CALL.endpoint,
    {"prompt": "she turns", "image_url": LINK, "end_user_id": "other-a1"},
)


def run(
    requests: tuple[dict[str, object], ...] | None = None,
    calls: tuple[Call, ...] = (FRAME_CALL, TAKE_CALL),
    questions: JudgeQuestions | None = None,
    **entries: object,
) -> RedrawEdit:
    return redraw_for(
        requests or (scene("from"), take_of("from")),
        "shot",
        *calls,
        scan=CALM,
        questions=questions or framing_acts_on_takes(),
        **entries,
    )


class TestTheFrameIsDrawnAgain:
    def test_the_frame_gets_a_redraw_right_after_it_and_not_an_edit(self) -> None:
        edit = run(framing=FRAMING)

        assert ids_in(edit) == ["from", "from-redraw1", "shot", "shot-redraw1"]
        assert edit.first_frame_fix is None
        assert edit.first_frame_redraw is not None
        assert edit.first_frame_redraw.request_id == "from-redraw1"
        assert request_in(edit, "from-redraw1")["redraws"] == "from"

    def test_the_redraw_of_the_frame_is_the_frame_again_with_the_framing_said_in_its_prompt(
        self,
    ) -> None:
        edit = run(framing=FRAMING)

        again, frame = request_in(edit, "from-redraw1"), request_in(edit, "from")
        assert again["input"]["prompt"] == amend_prompt(  # type: ignore[index]
            FRAME_PROMPT, [CLOSE, correction("framing")]
        )
        for field in ("kind", "endpoint", "shows"):
            assert again[field] == frame[field], field

    def test_the_redraw_of_the_take_starts_from_it_and_waits_for_it(self) -> None:
        edit = run(framing=FRAMING)

        again = request_in(edit, "shot-redraw1")
        assert again["input"]["image_url"] == "@ref:from-redraw1"  # type: ignore[index]
        assert "from-redraw1" in again["depends_on"]  # type: ignore[operator]
        assert "from" not in again["depends_on"]  # type: ignore[operator]

    def test_the_take_that_was_made_keeps_the_frame_it_took(self) -> None:
        edit = run(framing=FRAMING)

        assert request_in(edit, "shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]

    def test_with_every_fault_from_the_frame_the_prompt_of_the_take_says_nothing_new(self) -> None:
        edit = run(framing=FRAMING)

        assert edit.prompt == "she turns"

    def test_the_contract_is_raised_once_for_both_requests(self) -> None:
        edit = run(framing=FRAMING)

        assert edit.document["contract_version"] == "0.5.0"
        assert len([note for note in edit.notes if "contract_version" in note]) == 1

    def test_others_that_took_the_frame_follow_its_redraw_and_the_take_made_does_not(self) -> None:
        edit = run((scene("from"), take_of("from"), holder("from")), framing=FRAMING)

        assert request_in(edit, "taker")["input"]["image_urls"] == ["@ref:from-redraw1"]  # type: ignore[index]
        assert request_in(edit, "shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        assert edit.first_frame_redraw is not None
        assert edit.first_frame_redraw.repointed == ("taker",)

    def test_a_frame_that_is_a_redraw_already_is_drawn_again_from_that_redraw(self) -> None:
        requests = (scene("from"), redraw_request(1, "from"), take_of("from-redraw1"))

        edit = run(requests, framing=FRAMING)

        assert ids_in(edit) == ["from", "from-redraw1", "from-redraw2", "shot", "shot-redraw1"]
        prompt = request_in(edit, "from-redraw2")["input"]["prompt"]  # type: ignore[index]
        assert prompt == amend_prompt(FRAME_PROMPT, [CLOSE, correction("framing")])
        assert request_in(edit, "shot-redraw1")["input"]["image_url"] == "@ref:from-redraw2"  # type: ignore[index]

    def test_a_frame_whose_two_edits_are_spent_can_still_be_drawn_again(self) -> None:
        requests = (
            scene("from"),
            fix_of("from", 1),
            fix_of("from-fix1", 2, "from"),
            take_of("from-fix2"),
        )

        edit = run(requests, framing=FRAMING)

        assert edit.first_frame_redraw is not None
        assert edit.first_frame_redraw.request_id == "from-redraw1"
        assert request_in(edit, "shot-redraw1")["input"]["image_url"] == "@ref:from-redraw1"  # type: ignore[index]


class TestSeveralInheritedFaults:
    def test_every_inherited_sentence_goes_into_the_redraw_of_the_frame(self) -> None:
        edit = run(framing=FRAMING, anatomy=fault(SENTENCE, in_first_frame=True))

        frame = request_in(edit, "from-redraw1")["input"]["prompt"]  # type: ignore[index]
        # The sentences keep the order of the sheet, where the heavier fault comes first; the
        # corrections of their tags follow in the same order.
        assert frame == amend_prompt(
            FRAME_PROMPT, [SENTENCE, CLOSE, correction("anatomy"), correction("framing")]
        )
        assert edit.first_frame_fix is None

    def test_a_fault_of_the_take_itself_is_said_in_the_prompt_of_the_take_only(self) -> None:
        second = "Keep the gull in the sky."
        edit = run(framing=FRAMING, duplicate=fault(second))

        assert edit.prompt == amend_prompt("she turns", [second, correction("artefact")])
        assert second not in request_in(edit, "from-redraw1")["input"]["prompt"]  # type: ignore[index]

    def test_an_inherited_fault_that_is_not_framing_keeps_the_edit_of_the_frame(self) -> None:
        edit = run(anatomy=fault(in_first_frame=True), framing=fault(CLOSE))

        assert edit.first_frame_redraw is None
        assert edit.first_frame_fix is not None
        assert ids_in(edit) == ["from", "from-fix1", "shot", "shot-redraw1"]
        assert CLOSE in edit.prompt

    def test_a_fault_that_is_framing_by_its_tag_alone_counts_as_framing(self) -> None:
        edit = run(
            questions=framing_by_tag_acts_on_takes(),
            gaze_position=fault(CLOSE, in_first_frame=True),
        )

        assert edit.first_frame_redraw is not None
        assert edit.first_frame_fix is None


class TestWhenTheFrameCannotBeDrawnAgain:
    def test_a_frame_with_both_redraws_spent_flags_the_take_in_plain_words(self) -> None:
        requests = (
            scene("from"),
            redraw_request(1, "from"),
            redraw_request(2, "from"),
            take_of("from-redraw2"),
        )

        with pytest.raises(Refusal) as refused:
            run(requests, framing=FRAMING)

        message = str(refused.value)
        assert "shot shows a fault of the framing of its first frame from-redraw2" in message
        assert "cannot be drawn again first" in message
        assert "its chain already holds 2 redraws, the most allowed" in message
        assert "flag the take for the person" in message

    def test_another_take_of_the_frame_with_a_call_keeps_it_from_being_drawn_again(self) -> None:
        other = take_of("from") | {"id": "other"}

        with pytest.raises(Refusal, match=r"other already took this output and has a call"):
            run(
                (scene("from"), take_of("from"), other),
                calls=(FRAME_CALL, TAKE_CALL, OTHER_CALL),
                framing=FRAMING,
            )

    def test_a_frame_the_plan_does_not_make_cannot_be_drawn_again(self) -> None:
        file_frame = take_of(None) | {
            "input": {"prompt": "she turns", "image_url": "@file:/tmp/frame.png"}
        }

        with pytest.raises(Refusal, match=r"not a picture this plan makes.*drawn again first"):
            run((file_frame,), framing=FRAMING)

    def test_a_fault_that_is_not_framing_still_needs_an_edit_which_spent_edits_refuse(
        self,
    ) -> None:
        requests = (scene("from"), fix_of("from", 1), fix_of("from-fix1", 2, "from"))

        with pytest.raises(Refusal, match="cannot be fixed first"):
            run(
                (*requests, take_of("from-fix2")),
                anatomy=fault(in_first_frame=True),
            )


class TestTheDecision:
    """The decision flags exactly when the redraw command would refuse."""

    SPENT_EDITS = "its chain already holds 2 fixes, the most allowed"
    SPENT_REDRAWS = "its chain already holds 2 redraws, the most allowed"

    def verdict(self, frame: FirstFrame | None, *, framing: int, inherited: int = 1) -> str:
        faults = Faults(3, critical=3, inherited=inherited, inherited_framing=framing)
        take = Standing("video", 0, False, (), first_frame=frame)
        found = decide(faults, take)
        return f"{found.decision}: {found.why}"

    def test_a_framing_fault_from_a_frame_that_can_be_drawn_again_is_redrawn_after_it(self) -> None:
        found = self.verdict(FirstFrame("from", None, None), framing=1)

        assert found.startswith("redraw:")
        assert "after a redraw of its first frame" in found

    def test_spent_edits_do_not_hold_back_a_frame_that_is_drawn_again(self) -> None:
        found = self.verdict(FirstFrame("from", self.SPENT_EDITS, None), framing=1)

        assert found.startswith("redraw:")

    def test_spent_redraws_flag_the_take_and_say_the_frame_cannot_be_drawn_again(self) -> None:
        found = self.verdict(FirstFrame("from", None, self.SPENT_REDRAWS), framing=1)

        assert found.startswith("flag:")
        assert (
            "its first frame from shows the fault too, and cannot be drawn again first: " in found
        )
        assert self.SPENT_REDRAWS in found

    def test_a_fault_that_is_not_framing_goes_by_the_edits_and_not_by_the_redraws(self) -> None:
        spent_redraws = FirstFrame("from", None, self.SPENT_REDRAWS)
        spent_edits = FirstFrame("from", self.SPENT_EDITS, None)

        assert self.verdict(spent_redraws, framing=0).startswith("redraw:")
        assert "cannot be fixed first" in self.verdict(spent_edits, framing=0)

    def test_one_framing_fault_among_several_inherited_takes_the_redraw_rule(self) -> None:
        spent_redraws = FirstFrame("from", None, self.SPENT_REDRAWS)

        assert self.verdict(spent_redraws, framing=1, inherited=3).startswith("flag:")

    def test_a_frame_that_is_no_picture_of_the_plan_flags_a_framing_fault_too(self) -> None:
        found = self.verdict(None, framing=1)

        assert found.startswith("flag:")
        assert "cannot be drawn again first: its first frame is not a picture" in found

    def test_a_frame_that_cannot_be_drawn_again_does_not_matter_when_the_fault_is_not_from_it(
        self,
    ) -> None:
        spent_redraws = FirstFrame("from", None, self.SPENT_REDRAWS)

        assert self.verdict(spent_redraws, framing=0, inherited=0).startswith("redraw:")


class TestCountingTheFramingAmongTheInherited:
    def test_more_framing_than_inherited_faults_is_refused(self) -> None:
        with pytest.raises(ValueError, match="framing among the inherited cannot exceed"):
            Faults(2, inherited=1, inherited_framing=2)

    def test_a_negative_count_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must not be negative"):
            Faults(1, inherited_framing=-1)


class TestTheStandingOfTheFirstFrame:
    def frame_of(self, requests: tuple[dict[str, object], ...], *calls: Call) -> FirstFrame:
        status = status_for(parsed(toy_plan(*requests)), *calls)
        step = status.plan.step("shot")
        assert step is not None
        found = standing_of(status, step).first_frame
        assert found is not None
        return found

    def test_a_frame_with_both_edits_spent_can_still_be_drawn_again(self) -> None:
        requests = (
            scene("from"),
            fix_of("from", 1),
            fix_of("from-fix1", 2, "from"),
            take_of("from-fix2"),
        )

        found = self.frame_of(requests)

        assert found.blocker is not None
        assert found.redraw_blocker is None

    def test_a_frame_with_both_redraws_spent_can_no_longer_be_drawn_again(self) -> None:
        requests = (
            scene("from"),
            redraw_request(1, "from"),
            redraw_request(2, "from"),
            take_of("from-redraw2"),
        )

        found = self.frame_of(requests)

        assert found.redraw_blocker is not None
        assert "2 redraws" in found.redraw_blocker

    def test_the_take_itself_does_not_count_as_one_that_took_the_frame(self) -> None:
        found = self.frame_of((scene("from"), take_of("from")), FRAME_CALL, TAKE_CALL)

        assert found.blocker is None
        assert found.redraw_blocker is None
