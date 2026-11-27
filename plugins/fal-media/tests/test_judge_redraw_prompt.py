"""The prompt of a redraw: the prompt it was drawn from, with what the judge found added."""

from __future__ import annotations

import pytest
from fal_judge_docs import place, shows, still, toy_plan
from fal_plan_docs import parsed
from falkit.judge_redraw_prompt import amend_prompt, asks_for_writing
from falkit.plan_model import Step

BASE = "Mara on the pier at dawn."
CLOSE = "The camera is close: the face and shoulders fill the frame."


class TestAmendPrompt:
    def test_a_sentence_is_added_after_the_prompt(self) -> None:
        assert amend_prompt(BASE, [CLOSE]) == f"{BASE} {CLOSE}"

    def test_sentences_keep_the_order_the_judge_gave(self) -> None:
        assert amend_prompt(BASE, ["One.", "Two."]) == f"{BASE} One. Two."

    def test_a_prompt_that_ends_without_a_stop_gets_one_before_the_sentence(self) -> None:
        assert amend_prompt("Mara on the pier", [CLOSE]) == f"Mara on the pier. {CLOSE}"

    @pytest.mark.parametrize("stop", [".", "!", "?"])
    def test_any_stop_ends_the_prompt_as_it_is(self, stop: str) -> None:
        assert amend_prompt(f"Mara{stop}", ["Two."]) == f"Mara{stop} Two."

    def test_a_sentence_given_twice_is_added_once(self) -> None:
        assert amend_prompt(BASE, [CLOSE, CLOSE]) == f"{BASE} {CLOSE}"

    def test_a_sentence_the_prompt_holds_already_is_not_added_again(self) -> None:
        carrying = f"{BASE} {CLOSE}"

        assert amend_prompt(carrying, [CLOSE, "Two."]) == f"{carrying} Two."

    def test_the_second_redraw_carries_both_judgements(self) -> None:
        first = amend_prompt(BASE, ["Remove the second person."])

        second = amend_prompt(first, ["Remove the second person.", CLOSE])

        assert second == f"{BASE} Remove the second person. {CLOSE}"

    def test_nothing_to_add_leaves_the_prompt_as_it_is(self) -> None:
        assert amend_prompt(BASE, []) == BASE
        assert amend_prompt(BASE, ["", "  "]) == BASE

    def test_trailing_space_of_the_prompt_is_dropped(self) -> None:
        assert amend_prompt(f"{BASE}  \n", ["Two."]) == f"{BASE} Two."

    @pytest.mark.parametrize("base", ["", "   ", "\n"])
    def test_a_prompt_with_no_text_is_refused(self, base: str) -> None:
        with pytest.raises(ValueError, match="some text to amend"):
            amend_prompt(base, ["Two."])


def step_with(prompt: str = "Mara on the pier at dawn", **changes: object) -> Step:
    request = still("scene", input={"prompt": prompt, "resolution": "2K"}, **changes)
    found = parsed(toy_plan(request)).step("scene")
    assert found is not None
    return found


class TestAsksForWriting:
    @pytest.mark.parametrize(
        "prompt",
        [
            "Close on the log as she writes his name in ink.",
            "A child is writing on the wall.",
            "The page holds handwriting in blue ink.",
            "Gold lettering across the shop window.",
            "A signpost at the crossroads.",
            "An inscription cut into the stone.",
            "SHE WROTE A NOTE.",
        ],
    )
    def test_a_prompt_about_writing_lettering_or_a_sign(self, prompt: str) -> None:
        assert asks_for_writing(step_with(prompt))

    @pytest.mark.parametrize(
        "prompt",
        [
            "Mara on the pier at dawn",
            "A designer in the signal box, unwritten rules of the harbour.",
            "A bright harbour, a calm sea.",
        ],
    )
    def test_a_prompt_about_anything_else(self, prompt: str) -> None:
        assert not asks_for_writing(step_with(prompt))

    def test_a_shows_that_names_a_sign_counts_though_the_prompt_does_not(self) -> None:
        painted = shows(place=place("the pier", spec="a pier with a painted sign over the gate"))

        assert asks_for_writing(step_with(shows=painted))

    def test_a_shows_that_says_nothing_of_writing_does_not(self) -> None:
        assert not asks_for_writing(step_with(shows=shows(place=place("the pier"))))
