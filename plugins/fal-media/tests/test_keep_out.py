"""`keep_out` of a request: the things that must not appear, read from the plan, refused when a
prompt names one, and said as what is there when a redraw or a fix words a fault.
"""

from __future__ import annotations

import pytest
from fal_plan_docs import Json, plan, plan_of, plate, problems_in, request
from fal_redraw_docs import SCENE_CALL, fault, redraw_for, request_in, scene
from falkit.keep_out import KeepOut, named_in, scrub
from falkit.plan_loader import parse_plan


def problems_of(*requests: Json) -> tuple[str, ...]:
    return problems_in(plan_of(*requests))


ABOVE = "Above the box there is only empty black darkness."
ENTRY: Json = {"what": "lamp", "instead": ABOVE}
LAMP = KeepOut(what="lamp", instead=ABOVE)
BOX = "A gift box on a black floor"


def boxed(prompt: str, **changes: object) -> Json:
    return plate(id="box", input={"prompt": prompt}, keep_out=[ENTRY], **changes)


class TestTheReader:
    def test_a_request_without_keep_out_keeps_nothing_out(self) -> None:
        assert parse_plan(plan(request())).plan.steps[0].keep_out == ()  # type: ignore[union-attr]

    def test_an_entry_is_read_as_written(self) -> None:
        step = parse_plan(plan(boxed(BOX))).plan.steps[0]  # type: ignore[union-attr]

        assert step.keep_out == (LAMP,)

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("lamp", "requests[0]/keep_out must be a list"),
            (["lamp"], "requests[0]/keep_out[0] must be an object"),
            ([{"what": "lamp"}], "requests[0]/keep_out[0]/instead must be a non-empty text"),
            ([{"instead": ABOVE}], "requests[0]/keep_out[0]/what must be a non-empty text"),
            ([{**ENTRY, "why": "ugly"}], "keep_out[0] has fields the contract does not know: why"),
            (
                [{"what": "lamp", "instead": "No lamp."}],
                "requests[0]/keep_out[0]/instead names 'lamp'",
            ),
        ],
    )
    def test_a_fault_of_the_shape_is_named_with_its_place(
        self, value: object, message: str
    ) -> None:
        found = parse_plan(plan(plate(keep_out=value)))

        assert any(message in each for each in found.problems), found.problems


class TestThePromptOfARequest:
    def test_a_prompt_that_names_a_kept_out_thing_refuses_that_request(self) -> None:
        found = problems_of(boxed(f"{BOX}, its lamp out of frame."))

        assert found == (
            "box: input/prompt names lamp, which keep_out says must not appear; export the "
            "request again, or word the prompt as what is there instead: "
            f"{ABOVE}",
        )

    def test_a_prompt_that_names_none_has_no_problem(self) -> None:
        assert problems_of(boxed(f"{BOX}. {ABOVE}")) == ()

    def test_a_word_that_only_holds_the_name_is_not_naming_it(self) -> None:
        assert problems_of(boxed(f"{BOX} under a lampshade")) == ()

    def test_each_thing_is_named_once_in_the_problem(self) -> None:
        body = plate(
            id="box",
            input={"prompt": "A lamp. Another lamp. A neon sign."},
            keep_out=[ENTRY, {"what": "neon sign", "instead": "The wall is bare."}],
        )

        [found] = problems_of(body)

        assert "names lamp, neon sign" in found


class TestAWordedFault:
    def test_a_redraw_says_what_is_there_in_place_of_the_thing_the_judge_found(self) -> None:
        root = scene(keep_out=[ENTRY])
        edit = redraw_for(
            (root,), "scene", SCENE_CALL, anatomy=fault("Remove the round lamp at the top edge.")
        )

        again = request_in(edit, "scene-redraw1")
        assert "lamp" not in str(again["input"])
        assert ABOVE in str(again["input"]["prompt"])  # type: ignore[index]
        assert again["keep_out"] == [ENTRY]
        assert edit.prompt == again["input"]["prompt"]  # type: ignore[index]

    def test_a_redraw_of_a_request_that_keeps_nothing_out_words_the_fault_as_found(self) -> None:
        edit = redraw_for(
            (scene(),), "scene", SCENE_CALL, anatomy=fault("Remove the round lamp at the top edge.")
        )

        assert "Remove the round lamp at the top edge." in edit.prompt


class TestScrubbingAPrompt:
    def test_the_clause_that_names_the_thing_goes_and_the_sentence_of_what_is_there_follows(
        self,
    ) -> None:
        text = "A red box, one hard light from above, its lamp out of frame, black around."

        assert scrub(text, [LAMP]) == (
            f"A red box, one hard light from above, black around. {ABOVE}"
        )

    def test_a_text_that_does_not_name_it_is_left_as_it_was(self) -> None:
        text = "A red box,  on a black floor.\nDawn."

        assert scrub(text, [LAMP]) == text
        assert named_in(text, [LAMP]) == ()
