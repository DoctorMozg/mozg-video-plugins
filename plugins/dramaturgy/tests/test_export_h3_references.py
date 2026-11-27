"""The prompt of an H3 take that sends references: the person first, one role sentence for each
picture, the vendor's camera words and the two sound fields (MiniMax H3 reference guide and fal's
H3 Max reference-to-video schema; the wording is UNTESTED against a take).
"""

from __future__ import annotations

import pytest
from dramakit.export_budget import REFERENCE_TAKE_CHARS
from export_docs import Json, MakeSubject, plan_of, request
from last_frame_docs import H3
from look_docs import LOOKS, TOWN

TOWN_ID = str(TOWN["id"])


def sent(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> Json:
    return request(plan_of(make_subject, edits), shot)


class TestTheOrderOfThePictures:
    def test_the_person_comes_before_the_place_on_h3(self, make_subject: MakeSubject) -> None:
        urls = sent(make_subject, H3)["input"]["reference_image_urls"]

        assert urls == ["@ref:fisherman-ref", "@ref:harbour-plate"]

    def test_another_generator_keeps_the_place_first(self, make_subject: MakeSubject) -> None:
        urls = sent(make_subject, {})["input"]["image_urls"]

        assert urls == ["@ref:harbour-plate", "@ref:fisherman-ref"]


class TestOneRoleForEachPicture:
    def test_each_picture_is_named_by_its_position_and_its_one_job(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = sent(make_subject, H3)["input"]["prompt"]

        assert "Image 1: the fisherman." in prompt
        assert (
            "Image 2 is the place, used only for Fishing harbour, its fittings, materials, "
            "colours and light." in prompt
        )

    def test_the_old_wording_of_where_an_identity_comes_from_is_not_said(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = sent(make_subject, H3)["input"]["prompt"]

        assert "comes only from" not in prompt

    def test_a_look_with_no_plate_is_dressed_by_the_words_of_the_prompt(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = sent(make_subject, {**H3, **LOOKS, "shots[1].looks": [TOWN_ID]})["input"]["prompt"]

        assert "Image 1: the fisherman's face, hair and build." in prompt
        assert "The fisherman's clothes are the ones this prompt names." in prompt


class TestCameraAndSound:
    def test_a_close_shot_with_no_move_of_its_own_is_one_static_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, "shots[1].camera.size": "close-up", "shots[1].camera.movement": None}

        prompt = sent(make_subject, edits)["input"]["prompt"]

        assert "Static shot: the camera position and lens remain still. One continuous shot." in (
            prompt
        )

    def test_the_move_of_a_shot_is_one_sentence_of_the_vendor_vocabulary(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = sent(make_subject, H3, "s01")["input"]["prompt"]

        assert "Push in: the camera moves steadily toward the subject." in prompt
        assert (
            "Camera: wide shot, eye level; slow, until the nearest boat fills the lower third."
            in (prompt)
        )

    @pytest.mark.parametrize("shot", ["s01", "s02", "s03", "s04"])
    def test_both_sound_fields_close_the_prompt_on_lines_of_their_own(
        self, make_subject: MakeSubject, shot: str
    ) -> None:
        prompt = sent(make_subject, H3, shot)["input"]["prompt"]

        assert prompt.endswith(
            "\noverall_soundscape: The natural ambience of the setting; nobody speaks and every "
            "mouth stays closed.\nnon_diegetic_music: N/A"
        )


class TestTheBudget:
    @pytest.mark.parametrize("shot", ["s01", "s02", "s03", "s04"])
    def test_a_prompt_that_sends_references_stays_within_the_budget(
        self, make_subject: MakeSubject, shot: str
    ) -> None:
        prompt = sent(make_subject, H3, shot)["input"]["prompt"]

        assert len(prompt) <= REFERENCE_TAKE_CHARS
