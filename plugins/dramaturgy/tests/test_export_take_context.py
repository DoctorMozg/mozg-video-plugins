"""The context of a video request: what the shot asked of the generator, for the journal."""

from __future__ import annotations

import pytest
from dramakit.export_video_prompt import FRAMING_HOLDS, ONE_TAKE
from export_docs import LIP_SYNC, Json, MakeSubject, plan_of, problem_lines, request, requests
from face_view_docs import combined
from frame_docs import ON_FRAME
from last_frame_docs import ENDS_ON_AN_EDIT, ENDS_ON_PLATES, ENDS_ON_THE_NEXT_FRAME, H3

SHOTS = ["s01", "s02", "s03", "s04"]
ON_FRAME_PARTS = ["cast", "start_state", "action", "camera", "audio", "end_state"]
QUOTED_AT = "shots[1].action"
QUOTED = 'The fisherman calls "Cast off!" and coils the wet rope.'


def context_of(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> Json:
    context = request(plan_of(make_subject, edits), shot_id)["context"]
    assert isinstance(context, dict)
    return context


class TestWhichRequestsGetIt:
    @pytest.mark.parametrize("shot_id", SHOTS)
    def test_every_video_request_has_one(self, make_subject: MakeSubject, shot_id: str) -> None:
        assert "context" in request(plan_of(make_subject), shot_id)

    def test_no_other_request_has_one(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, ENDS_ON_AN_EDIT)

        others = [each["id"] for each in requests(plan) if each["kind"] != "video"]
        assert others
        assert [each for each in requests(plan) if each["id"] in others and "context" in each] == []

    def test_the_plan_with_contexts_keeps_to_the_contract(self, make_subject: MakeSubject) -> None:
        assert problem_lines(plan_of(make_subject, ENDS_ON_AN_EDIT)) == []


class TestTheCameraWords:
    def test_the_size_the_angle_and_the_movement_are_those_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        context = context_of(make_subject, "s01")

        assert [context[key] for key in ("size", "angle", "movement")] == [
            "wide",
            "eye level",
            "push in",
        ]

    def test_a_word_the_camera_leaves_blank_is_left_out(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].camera.angle": "  ", "shots[1].camera.movement": None}

        context = context_of(make_subject, "s02", edits)

        assert "angle" not in context
        assert "movement" not in context
        assert context["size"] == "medium"

    def test_a_shot_without_a_camera_has_no_camera_word(self, make_subject: MakeSubject) -> None:
        context = context_of(make_subject, "s02", {"shots[1].camera": None})

        assert not {"size", "angle", "movement"} & context.keys()
        assert context["on_frame"] is False


class TestHowTheTakeStartsAndEnds:
    def test_a_shot_on_a_first_frame_says_so_and_a_shot_on_none_says_not(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ON_FRAME)

        assert request(plan, "s02")["context"]["on_frame"] is True
        assert request(plan, "s01")["context"]["on_frame"] is False

    @pytest.mark.parametrize(
        ("edits", "form"),
        [
            pytest.param(ENDS_ON_AN_EDIT, "edit", id="an edit of the first frame"),
            pytest.param(
                ENDS_ON_THE_NEXT_FRAME, "next_shot", id="the first frame of the next shot"
            ),
            pytest.param(ENDS_ON_PLATES, "plates", id="a picture drawn from the plates"),
        ],
    )
    def test_the_form_of_the_last_frame_is_written_as_the_contract_spells_it(
        self, make_subject: MakeSubject, edits: Json, form: str
    ) -> None:
        context = context_of(make_subject, "s02", edits)

        assert (context["on_frame"], context["last_frame"]) == (True, form)

    def test_a_shot_with_no_last_frame_has_no_such_key(self, make_subject: MakeSubject) -> None:
        assert "last_frame" not in context_of(make_subject, "s02", ON_FRAME)

    def test_a_shot_that_ends_on_the_next_one_leaves_that_one_with_its_own_context(
        self, make_subject: MakeSubject
    ) -> None:
        context = context_of(make_subject, "s03", ENDS_ON_THE_NEXT_FRAME)

        assert (context["on_frame"], "last_frame" in context) == (True, False)

    def test_a_synced_shot_writes_the_voice_and_the_last_frame_together(
        self, make_subject: MakeSubject
    ) -> None:
        # fal takes target audio and an end image on this endpoint; no run paired them, UNTESTED.
        plan = plan_of(make_subject, combined(ENDS_ON_AN_EDIT, LIP_SYNC, H3))

        sent = request(plan, "s02")
        assert (sent["input"]["target_audio_url"], sent["input"]["end_image_url"]) == (
            "@ref:narration_s01",
            "@ref:frame-2",
        )
        assert (sent["context"]["on_frame"], sent["context"]["last_frame"]) == (True, "edit")
        assert problem_lines(plan) == []


class TestHowThePromptWasMade:
    def test_a_shot_on_no_frame_names_every_part_that_said_something_in_order(
        self, make_subject: MakeSubject
    ) -> None:
        context = context_of(make_subject, "s02")

        assert context["prompt_parts"] == [
            "style",
            "location",
            "characters",
            "staging",
            "start_state",
            "action",
            "camera",
            "audio",
            "end_state",
        ]

    def test_a_shot_on_a_first_frame_names_the_motion_parts_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert context_of(make_subject, "s02", ON_FRAME)["prompt_parts"] == ON_FRAME_PARTS

    def test_a_part_with_nothing_to_say_is_not_named(self, make_subject: MakeSubject) -> None:
        # Shot s03 has no sound to say, so its frame prompt has no audio part.
        context = context_of(make_subject, "s03", ENDS_ON_THE_NEXT_FRAME)

        assert "audio" not in context["prompt_parts"]
        assert context["prompt_parts"] == ["cast", "start_state", "action", "camera", "end_state"]

    def test_a_continuing_shot_names_its_continuation_first(
        self, make_subject: MakeSubject
    ) -> None:
        assert context_of(make_subject, "s03")["prompt_parts"][0] == "continuation"

    @pytest.mark.parametrize("shot_id", SHOTS)
    def test_the_counts_are_those_of_the_prompt_sent(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        sent = request(plan_of(make_subject, ENDS_ON_AN_EDIT), shot_id)
        prompt = str(sent["input"]["prompt"])

        assert sent["context"]["prompt_words"] == len(prompt.split())
        assert sent["context"]["prompt_chars"] == len(prompt)

    def test_a_frame_prompt_is_shorter_than_the_prompt_of_the_same_shot_on_none(
        self, make_subject: MakeSubject
    ) -> None:
        on_frame = context_of(make_subject, "s02", ON_FRAME)["prompt_words"]

        assert on_frame < context_of(make_subject, "s02")["prompt_words"]


class TestTheSentencesThePromptMustKeep:
    def test_a_moving_camera_keeps_its_camera_line_and_the_one_take_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        assert context_of(make_subject, "s01")["prompt_literals"] == [
            "Camera: wide shot, eye level, push in; slow, until the nearest boat fills the lower "
            "third.",
            ONE_TAKE,
        ]

    def test_a_static_camera_also_keeps_the_locked_off_line(
        self, make_subject: MakeSubject
    ) -> None:
        assert context_of(make_subject, "s02")["prompt_literals"] == [
            "Camera: medium shot, eye level, static.",
            FRAMING_HOLDS,
            ONE_TAKE,
        ]

    @pytest.mark.parametrize("shot_id", SHOTS)
    def test_each_of_them_stands_in_the_prompt_sent(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        sent = request(plan_of(make_subject, combined(ON_FRAME, {QUOTED_AT: QUOTED})), shot_id)

        prompt = str(sent["input"]["prompt"])
        assert [each for each in sent["context"]["prompt_literals"] if each not in prompt] == []

    @pytest.mark.parametrize(
        ("text", "quotes"),
        [
            ('He shouts "Cast off!" and "Now!" to the boy.', ['"Cast off!"', '"Now!"']),
            ("He shouts “Cast off!” to the boy.", ["“Cast off!”"]),
        ],
    )
    def test_a_quote_in_the_shot_is_kept_after_the_camera_lines(
        self, make_subject: MakeSubject, text: str, quotes: list[str]
    ) -> None:
        literals = context_of(make_subject, "s02", {QUOTED_AT: text})["prompt_literals"]

        assert literals[3:] == quotes

    def test_an_apostrophe_is_no_quote(self, make_subject: MakeSubject) -> None:
        edits = {QUOTED_AT: "He coils the boy's rope on the pier."}

        assert len(context_of(make_subject, "s02", edits)["prompt_literals"]) == 3

    def test_a_shot_that_names_a_cut_drops_the_one_take_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {QUOTED_AT: "He coils the rope. Cut to the boat."}

        assert ONE_TAKE not in context_of(make_subject, "s02", edits)["prompt_literals"]

    def test_a_prompt_with_nothing_to_keep_has_no_such_key(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].camera": None, QUOTED_AT: "He coils the rope. Cut to the boat."}

        assert "prompt_literals" not in context_of(make_subject, "s02", edits)
