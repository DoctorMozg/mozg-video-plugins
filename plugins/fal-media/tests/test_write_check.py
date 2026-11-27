"""`falkit write check`: the prompt a writer wrote must keep what the draft keeps."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fal_judge_rig import JudgeRig
from fal_write_docs import ANCHOR, DRAFT, ROLE, prompt_file, run_write, scene
from falkit.command import EXIT_OK, EXIT_REFUSED

MakeJudge = Callable[..., JudgeRig]
LITERAL = "Soft light, low mist."
GOOD = f"{ROLE} {ANCHOR} Mara faces the camera in close-up, a lantern in her hand. {LITERAL}"


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    request = scene(
        "scene",
        context={"prompt_literals": [LITERAL]},
        keep_out=[{"what": "lamp", "instead": "The shelf is bare."}],
    )
    return make_judge(request)


def checked(rig: JudgeRig, text: str) -> tuple[int, str]:
    done = run_write(
        rig, "check", str(rig.plan_path), "--step", "scene", "--prompt", str(prompt_file(rig, text))
    )
    return done.status, done.err


class TestAPromptThatPasses:
    def test_a_new_prompt_with_everything_kept_passes(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD)

        assert (status, err) == (EXIT_OK, "")


class TestEachReasonToRefuse:
    def test_an_empty_prompt(self, rig: JudgeRig) -> None:
        status, err = checked(rig, "  ")

        assert status == EXIT_REFUSED
        assert "the prompt is empty" in err

    def test_the_draft_with_words_added_is_no_new_prompt(self, rig: JudgeRig) -> None:
        status, err = checked(rig, DRAFT + " The camera is close.")

        assert status == EXIT_REFUSED
        assert "write a new prompt" in err

    def test_an_anchor_line_that_is_not_word_for_word(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD.replace("grey bob", "silver hair"))

        assert status == EXIT_REFUSED
        assert "anchor lines are not word for word" in err
        assert ANCHOR in err

    def test_a_reference_sentence_that_was_reworded(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD.replace("keep its layout and light", "use it loosely"))

        assert status == EXIT_REFUSED
        assert "reference sentences are changed or missing" in err

    def test_references_that_come_in_another_order(self, make_judge: MakeJudge) -> None:
        both = (
            "Image 1 is the pier. Image 2 is the lantern. Mara: a woman, a green coat. A lantern."
        )
        laid = make_judge(scene("scene", both))

        reordered = (
            "Image 2 is the lantern. Image 1 is the pier. Mara: a woman, a green coat. A lantern."
        )
        status, err = checked(laid, reordered)

        assert status == EXIT_REFUSED
        assert "references come in the order Image 2, Image 1" in err

    def test_a_named_thing_that_went_missing(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD.replace("a lantern in her hand", "a light in her hand"))

        assert status == EXIT_REFUSED
        assert "named things are missing: lantern" in err

    def test_a_sentence_the_prompt_must_keep(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD.replace(LITERAL, "Soft light."))

        assert status == EXIT_REFUSED
        assert LITERAL in err

    def test_a_thing_that_is_to_stay_out_of_the_picture(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD + " Her lamp is out of frame.")

        assert status == EXIT_REFUSED
        assert "what must stay out of the picture: lamp" in err

    def test_a_word_that_only_contains_the_kept_out_thing_is_no_mention(
        self, rig: JudgeRig
    ) -> None:
        status, _ = checked(rig, GOOD + " Her lampshade-free hair is tied.")

        assert status == EXIT_OK

    def test_a_prompt_longer_than_the_model_takes(self, rig: JudgeRig) -> None:
        status, err = checked(rig, GOOD + " word" * 800)

        assert status == EXIT_REFUSED
        assert "characters; the most for this model is 3000" in err

    def test_a_cover_title_that_is_not_spelled_as_written(self, make_judge: MakeJudge) -> None:
        laid = make_judge(scene("scene", shows={"cover": {"title": "Night Market"}}))

        status, err = checked(laid, "A wide plate with the title Night Mrket in the open space.")

        assert status == EXIT_REFUSED
        assert "cover title" in err

    def test_a_model_no_writer_knows(self, make_judge: MakeJudge) -> None:
        laid = make_judge(scene("scene", endpoint="fal-ai/some-new-model"))

        status, err = checked(laid, GOOD)

        assert status == EXIT_REFUSED
        assert "no prompt writer knows" in err
