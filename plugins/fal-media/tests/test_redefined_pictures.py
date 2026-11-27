"""A prompt that recasts a reference picture for the shot is refused for that request alone."""

from __future__ import annotations

import pytest
from fal_plan_docs import plan_of, problems_in, request, shipped_checker

PHONE = "Image 1 is the desk phone; in this shot it is a black rotary-dial telephone."


def problems_of(prompt: str) -> tuple[str, ...]:
    return problems_in(plan_of(request(input={"duration": "4", "prompt": prompt})))


class TestARecastPicture:
    def test_a_picture_said_to_be_another_thing_in_this_shot_refuses_the_request(self) -> None:
        assert problems_of(PHONE) == (
            'clip: input/prompt says Image 1 is "the desk phone; in this shot it is a black '
            'rotary-dial telephone.": a picture is drawn as it is, so name it as it is, or draw '
            "a picture of the prop as this shot needs it",
        )

    @pytest.mark.parametrize(
        "prompt",
        [
            "@Image2 is her keys, replaced by one black car fob.",
            "Image 2 is the ice pack, which becomes a bag of frozen peas.",
            "Image 3 is the monitor, a bulky beige CRT this time.",
            "Image 1 is the chair, a wooden bench instead.",
        ],
    )
    def test_each_form_of_recasting_is_found(self, prompt: str) -> None:
        assert len(problems_of(prompt)) == 1

    def test_only_the_recasting_request_is_held(self) -> None:
        plain = request(id="plain", input={"duration": "4", "prompt": "Image 1 is the phone."})
        recast = request(id="recast", input={"duration": "4", "prompt": PHONE})

        review = shipped_checker().review(plan_of(plain, recast))

        assert set(review.input_problems) == {"recast"}


class TestWhatPasses:
    def test_a_picture_named_as_it_is_passes(self) -> None:
        assert problems_of("Image 1 is the beige desk phone with six small lamps.") == ()

    def test_a_recasting_word_outside_the_picture_s_sentence_passes(self) -> None:
        prompt = "Image 1 is the floor plan. Each block becomes what it stands for."

        assert problems_of(prompt) == ()

    def test_the_word_belongs_to_the_picture_it_follows(self) -> None:
        prompt = "Image 1 is the room and Image 2 is the phone, a rotary one in this shot."

        assert problems_of(prompt) == (
            'clip: input/prompt says Image 2 is "the phone, a rotary one in this shot.": a '
            "picture is drawn as it is, so name it as it is, or draw a picture of the prop as "
            "this shot needs it",
        )
