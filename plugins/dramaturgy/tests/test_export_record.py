"""The prompt of an H3 take on a first frame is the record of the vendor's image-to-video guide:
its fixed first line, one description and the two sound fields (MiniMax H3 base prompt guide, the
image-to-video format; the wording is UNTESTED against a take).
"""

from __future__ import annotations

import re

import pytest
from cue_docs import cue_doc, only
from export_docs import LIP_SYNC, Json, MakeSubject, plan_of, request
from face_view_docs import combined
from frame_docs import ON_FRAME
from last_frame_docs import H3

FIRST_LINE = (
    "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) "
    "is fully referenced."
)
GOLDEN = (
    f"{FIRST_LINE}\n\n"
    "integrated_multimodal_description: [Shot 1] Medium shot at eye level, cinematic. "
    "The fisherman: male, short grey hair under a dark wool cap, calm and weathered. "
    "Starting state: the rope lies in a loose heap at his feet. "
    "A fisherman in a yellow oilskin coat coils a wet rope on the pier. "
    "Static shot: the camera position and lens remain still. One continuous shot. "
    "Ending state: the rope is coiled and he turns toward the boat.\n"
    "overall_soundscape: The natural ambience of the setting; nobody speaks and every mouth "
    "stays closed.\n"
    "non_diegetic_music: N/A"
)
ON_H3: Json = {**ON_FRAME, **H3}
SYNC: Json = {"shots[1].audio_content": "sync_sfx"}
DOOR: Json = only("audio_cues", cue_doc("door", shot="s02", intent="a door slams"))


def record(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> str:
    return str(request(plan_of(make_subject, edits), shot)["input"]["prompt"])


class TestTheRecordOfATakeOnAFirstFrame:
    def test_a_silent_take_is_the_whole_record(self, make_subject: MakeSubject) -> None:
        assert record(make_subject, ON_H3) == GOLDEN

    @pytest.mark.parametrize(("written", "said"), [("low", "low"), ("high", "high")])
    def test_a_short_angle_word_opens_the_record_like_its_full_form(
        self, make_subject: MakeSubject, written: str, said: str
    ) -> None:
        prompt = record(make_subject, {**ON_H3, "shots[1].camera.angle": written})

        assert f"Medium shot from a {said} angle, cinematic." in prompt

    def test_a_written_line_is_carried_by_the_supplied_voice_and_nothing_else_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = record(make_subject, combined(ON_H3, LIP_SYNC))

        assert (
            "overall_soundscape: The natural ambience of the setting; the supplied audio carries "
            "the voice of the fisherman; preserve its spoken voice and timing, with precise lip "
            "articulation and continuous natural micro-expressions.\n" in prompt
        )
        assert "mouth stays closed" not in prompt

    def test_the_description_names_no_bracket_camera_command(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = record(make_subject, ON_H3)

        assert re.findall(r"\[[^\]]*\]", prompt) == ["[Shot 1]", "[Shot 1]"]

    @pytest.mark.parametrize(
        ("movement", "said"),
        [
            ("push in", "Push in: the camera moves steadily toward the subject."),
            ("orbit", "Arc shot: the camera circles the subject."),
            ("handheld", "Shake: the camera carries a slight handheld shake."),
        ],
    )
    def test_a_move_is_one_sentence_of_the_vendor_vocabulary(
        self, make_subject: MakeSubject, movement: str, said: str
    ) -> None:
        prompt = record(make_subject, {**ON_H3, "shots[1].camera.movement": movement})

        assert f"{said} One continuous shot." in prompt
        assert "Static shot" not in prompt

    def test_a_shot_that_names_a_cut_is_not_asked_for_one_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_H3, "shots[1].action": "He coils the rope, then cut to the boat."}

        assert "One continuous shot" not in record(make_subject, edits)

    def test_an_event_inside_the_take_is_timed_and_one_past_its_end_is_not(
        self, make_subject: MakeSubject
    ) -> None:
        inside = record(make_subject, {**ON_H3, **SYNC, **DOOR, "shots[1].event_s": 1.5})
        past = record(make_subject, {**ON_H3, **SYNC, **DOOR, "shots[1].event_s": 40})

        assert "A door slams, in sync with the picture at 1.5 s; nobody speaks" in inside
        assert "A door slams, in sync with the picture; nobody speaks" in past


class TestOtherTakesKeepTheirProse:
    def test_a_take_on_a_first_frame_of_another_generator_is_not_a_record(
        self, make_subject: MakeSubject
    ) -> None:
        assert "integrated_multimodal_description" not in record(make_subject, ON_FRAME)

    def test_an_h3_take_on_no_frame_is_not_a_record(self, make_subject: MakeSubject) -> None:
        assert "integrated_multimodal_description" not in record(make_subject, H3, "s01")
