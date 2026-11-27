"""The sentence after the camera of a static shot that says the camera and the framing stay put."""

from __future__ import annotations

import pytest
from export_docs import Json, MakeSubject, plan_of, request
from frame_docs import ON_FRAME
from insert_docs import insert_of, with_inserts
from last_frame_docs import H3

HOLDS = "The camera stays locked off and the framing holds."
ONE_TAKE = "One continuous shot, no cuts."
CAMERA_OF_S02 = "Camera: medium shot, eye level, static."
GENTLE = "Camera: medium shot, eye level, slow push in."
NOT_REQUIRED: Json = {"shots[1].camera.hold_required": False}


def prompt_of(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> str:
    return str(request(plan_of(make_subject, edits), shot_id)["input"]["prompt"])


class TestWhichShotsGetIt:
    @pytest.mark.parametrize("shot_id", ["s02", "s03", "s04"])
    def test_a_static_shot_says_it_once_after_its_camera_sentence(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        prompt = prompt_of(make_subject, shot_id)

        assert prompt.count(HOLDS) == 1
        assert f"static. {HOLDS} {ONE_TAKE}" in prompt

    def test_a_moving_camera_does_not_say_it(self, make_subject: MakeSubject) -> None:
        assert HOLDS not in prompt_of(make_subject, "s01")

    def test_a_shot_with_no_camera_does_not_say_it(self, make_subject: MakeSubject) -> None:
        assert HOLDS not in prompt_of(make_subject, "s02", {"shots[1].camera": None})

    def test_a_shot_with_a_camera_and_no_movement_does_not_say_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert HOLDS not in prompt_of(make_subject, "s02", {"shots[1].camera.movement": None})

    def test_a_movement_spelled_in_capitals_is_still_static(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s02", {"shots[1].camera.movement": "Static"})

        assert HOLDS in prompt

    def test_a_shot_that_names_a_cut_keeps_it_though_it_drops_the_one_take_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].action": "Wide on the pier. Cut to a close-up of the rope."}

        prompt = prompt_of(make_subject, "s02", edits)

        assert (HOLDS in prompt, ONE_TAKE in prompt) == (True, False)


class TestWhetherTheHoldIsRequired:
    def test_a_shot_with_no_hold_requirement_asks_for_a_gentle_move_not_a_lock(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s02", NOT_REQUIRED)

        assert GENTLE in prompt
        assert HOLDS not in prompt
        assert "static" not in prompt

    def test_a_shot_with_a_required_hold_still_asks_for_a_lock(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s02", {"shots[1].camera.hold_required": True})

        assert f"{CAMERA_OF_S02} {HOLDS}" in prompt

    def test_a_shot_with_an_insert_over_it_is_held_whatever_the_field_says(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**with_inserts(insert_of("s02", 1)), **NOT_REQUIRED}
        export = plan_of(make_subject, edits)

        prompt = str(request(export, "s02")["input"]["prompt"])
        assert HOLDS in prompt
        assert GENTLE not in prompt
        assert request(export, "s02")["shows"]["motion"]["hold_required"] is True

    def test_h3_max_gets_the_slow_push_in_in_the_words_of_the_vendor_guide(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s02", {**H3, **NOT_REQUIRED})

        assert "Slow push in: the camera moves very slowly toward the subject." in prompt
        assert "Static shot" not in prompt

    def test_the_plan_says_the_hold_is_not_required_so_that_a_drift_is_minor(
        self, make_subject: MakeSubject
    ) -> None:
        shows = request(plan_of(make_subject, NOT_REQUIRED), "s02")["shows"]

        assert shows["motion"]["static"] is True
        assert shows["motion"]["hold_required"] is False

    def test_the_plan_says_the_hold_is_required_when_the_shot_asks_for_it(
        self, make_subject: MakeSubject
    ) -> None:
        shows = request(plan_of(make_subject, {"shots[1].camera.hold_required": True}), "s02")[
            "shows"
        ]

        assert shows["motion"]["hold_required"] is True


class TestWhereItStands:
    def test_a_shot_on_a_first_frame_says_it_as_well(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, "s02", ON_FRAME)

        assert f"{CAMERA_OF_S02} {HOLDS}" in prompt

    def test_h3_max_says_it_in_the_words_of_the_vendor_guide(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, "s02", H3)

        assert (
            "Camera: medium shot, eye level. Static shot: the camera position and lens remain "
            "still. One continuous shot." in prompt
        )
        assert HOLDS not in prompt
