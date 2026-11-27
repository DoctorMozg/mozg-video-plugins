"""A picture that copies its reference is drawn again from words, never edited: the edit would
repeat the copy."""

from __future__ import annotations

from fal_judge_docs import answered, still, toy_plan
from fal_plan_docs import PLATE, Json, parsed, shipped_schemas, status_for
from fal_redraw_docs import fault, request_in
from falkit.judge_answer import Answer, check_answer
from falkit.judge_copies import COPIES_KEY
from falkit.judge_decision import Faults, decide, verdict_for
from falkit.judge_redraw import plan_redraw
from falkit.judge_sheet import build_sheet
from falkit.judge_standing import Standing

EDIT = f"{PLATE}/edit"
PHOTO = "@file:photos/card.jpg"
COPIED = (
    "Image 1 is the source photo, used only for what it shows. Keep these as the pictures show "
    "them. A printed card, like the card of picture 1, flat on a grey ground, no text."
)


def card(**changes: object) -> Json:
    body: Json = {
        "endpoint": EDIT,
        "input": {"prompt": COPIED, "image_urls": [PHOTO], "resolution": "2K"},
    }
    return still("card", **(body | changes))


def fix_of_card() -> Json:
    return still(
        "card-fix1",
        endpoint=EDIT,
        fixes="card",
        depends_on=["card"],
        input={"prompt": "plain, blank and unlabelled", "image_urls": ["@ref:card"]},
    )


def copied_answer(judged: str, *requests: Json) -> tuple[Answer, Json]:
    document = toy_plan(*requests)
    plan = parsed(document)
    step = plan.step(judged)
    assert step is not None
    sheet = build_sheet(plan, step)
    entries = answered(sheet, **{COPIES_KEY: fault("Draw a new card.")})
    return check_answer(sheet, entries, fixable=True), document


class TestTheDecision:
    def test_a_copy_goes_to_a_redraw_with_every_edit_left(self) -> None:
        verdict = decide(Faults(1, copies=1), Standing("image", 0, False, (), 0, False, ()))

        assert verdict.decision == "redraw"
        assert "copies" in verdict.why

    def test_a_copy_is_never_a_fix_whatever_else_failed_or_how_many_fixes_remain(self) -> None:
        for fixes in (0, 1):
            for acting in (1, 3):
                standing = Standing("image", fixes, fixes > 0, (), 0, False, ())

                assert decide(Faults(acting, copies=1), standing).decision != "fix"

    def test_the_answer_counts_the_copy_fault(self) -> None:
        answer, _ = copied_answer("card", card())

        assert Faults.of(answer).copies == 1

    def test_the_verdict_on_a_copying_edit_is_a_redraw(self) -> None:
        answer, document = copied_answer("card", card())

        assert verdict_for(answer, status_for(parsed(document))).decision == "redraw"

    def test_the_verdict_on_a_fix_that_still_copies_is_a_redraw_not_a_second_fix(self) -> None:
        answer, document = copied_answer("card-fix1", card(), fix_of_card())

        assert verdict_for(answer, status_for(parsed(document))).decision == "redraw"


class TestTheRedraw:
    def drawn(self, judged: str, *requests: Json) -> Json:
        answer, document = copied_answer(judged, *requests)
        edit = plan_redraw(document, status_for(parsed(document)), answer, shipped_schemas())
        return request_in(edit, edit.request_id)

    def test_it_is_a_text_to_image_request_with_no_picture_sent(self) -> None:
        again = self.drawn("card", card())

        assert again["endpoint"] == PLATE
        assert "image_urls" not in again["input"]  # type: ignore[operator]
        assert again["redraws"] == "card"

    def test_no_wording_points_at_a_picture_that_is_not_sent(self) -> None:
        prompt = self.drawn("card", card())["input"]["prompt"]  # type: ignore[index]

        assert "Image 1" not in prompt
        assert "picture 1" not in prompt
        assert "A printed card, flat on a grey ground, no text." in prompt
        assert "Draw a new card." in prompt

    def test_a_copying_fix_is_redrawn_from_the_root_and_not_edited(self) -> None:
        again = self.drawn("card-fix1", card(), fix_of_card())

        assert again["redraws"] == "card"
        assert again["endpoint"] == PLATE
        assert "image_urls" not in again["input"]  # type: ignore[operator]

    def test_a_plate_made_in_the_plan_stays_a_reference_of_the_edit(self) -> None:
        plate = still("plate")
        body = card(
            input={"prompt": COPIED, "image_urls": [PHOTO, "@ref:plate"]}, depends_on=["plate"]
        )

        again = self.drawn("card", plate, body)

        assert again["endpoint"] == EDIT
        assert again["input"]["image_urls"] == ["@ref:plate"]  # type: ignore[index]
        assert again["depends_on"] == ["plate"]


class TestTheQuestion:
    @staticmethod
    def keys(*requests: Json) -> list[str]:
        plan = parsed(toy_plan(*requests))
        step = plan.step(str(requests[-1]["id"]))
        assert step is not None
        return [each.key for each in build_sheet(plan, step).questions]

    def test_a_picture_that_sent_a_reference_is_asked_whether_it_copies_it(self) -> None:
        assert COPIES_KEY in self.keys(card())

    def test_a_picture_drawn_from_words_is_not_asked(self) -> None:
        assert COPIES_KEY not in self.keys(still("scene"))
