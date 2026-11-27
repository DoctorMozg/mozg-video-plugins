"""A shot that opens on a first frame in the generation plan: the frame is drawn like a plate, the
shot goes to image-to-video with it, and no other shot takes it as a reference.
"""

from __future__ import annotations

import pytest
from dramakit.export_wording import ONE_CANVAS, PLAIN_SURFACES
from export_docs import (
    EMPTY_PLACE,
    EVEN_LIGHT,
    Json,
    MakeSubject,
    ids,
    plan_of,
    problem_lines,
    request,
    unsent_tokens,
)
from frame_docs import FRAME_ASSET, ON_FRAME, WITH_FRAME
from look_docs import LOOKS, TOWN

H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}
USER_FRAME: Json = {
    "assets": lambda old: [
        *old,
        {
            "id": "frame-1",
            "kind": "first frame",
            "source": "user",
            "file": "frames/opening.png",
        },
    ]
}


class TestTheRequestOfAShotOnAFrame:
    def test_it_goes_to_image_to_video_with_the_frame_and_no_aspect_field(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, ON_FRAME), "s02")

        assert sent["endpoint"] == "bytedance/seedance-2.5/image-to-video"
        assert sent["input"] == {
            "prompt": sent["input"]["prompt"],
            "image_url": "@ref:frame-1",
            "resolution": "720p",
            "duration": "4",
            "generate_audio": True,
        }

    def test_it_waits_for_the_request_that_draws_the_frame(self, make_subject: MakeSubject) -> None:
        sent = request(plan_of(make_subject, ON_FRAME), "s02")

        assert sent["depends_on"] == ["frame-1"]

    def test_its_prompt_names_no_reference_and_leaves_the_cast_to_the_frame(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ON_FRAME)
        prompt = request(plan, "s02")["input"]["prompt"]

        assert unsent_tokens(request(plan, "s02")) == []
        assert "@Image" not in prompt
        assert "The fisherman: male, late 50s" not in prompt
        assert "comes only from" not in prompt

    def test_the_shot_keeps_its_length_and_tier_as_any_other(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, {**ON_FRAME, "shots[1].planned_s": 6}), "s02")

        assert (sent["input"]["duration"], sent["expect"]["duration_s"]) == ("6", 6)

    def test_h3_max_writes_the_frame_and_a_number_of_seconds_and_no_aspect(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, {**ON_FRAME, **H3}), "s02")

        assert sent["endpoint"] == "minimax/h3-max/image-to-video"
        assert sent["input"] == {
            "prompt": sent["input"]["prompt"],
            "prompt_expansion_mode": "disabled",
            "image_url": "@ref:frame-1",
            "resolution": "768P",
            "duration": 4,
        }

    def test_a_frame_the_user_supplies_is_a_file_and_waits_for_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**USER_FRAME, "shots[1].first_frame": "frame-1"}
        plan = plan_of(make_subject, edits)

        sent = request(plan, "s02")
        assert (sent["input"]["image_url"], "depends_on" in sent) == (
            "@file:frames/opening.png",
            False,
        )
        assert "frame-1" not in ids(plan)

    def test_shots_that_share_a_frame_share_its_one_request(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**ON_FRAME, "shots[3].first_frame": "frame-1"})

        assert ids(plan).count("frame-1") == 1
        assert request(plan, "s04")["input"]["image_url"] == "@ref:frame-1"

    def test_a_shot_that_names_no_frame_goes_where_it_went_before(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ON_FRAME)

        assert request(plan, "s01")["endpoint"].endswith("reference-to-video")
        assert request(plan, "s01")["input"]["image_urls"] == ["@ref:harbour-plate"]


class TestTheFrameItself:
    def test_it_is_drawn_from_the_plate_it_starts_from_as_an_edit(
        self, make_subject: MakeSubject
    ) -> None:
        drawn = request(plan_of(make_subject, ON_FRAME), "frame-1")

        assert (drawn["kind"], drawn["endpoint"], drawn["depends_on"]) == (
            "image",
            "fal-ai/nano-banana-pro/edit",
            ["fisherman-ref"],
        )
        assert drawn["input"]["image_urls"] == ["@ref:fisherman-ref"]
        assert drawn["input"]["aspect_ratio"] == "9:16"

    def test_its_prompt_composes_its_pictures_into_the_moment_of_its_brief(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, ON_FRAME), "frame-1")["input"]["prompt"]

        assert prompt.startswith(
            "Image 1 is the character reference of the fisherman, used only for the face, hair, "
            "build and clothes of the person. Compose what they show into the one moment this "
            "brief describes; where the brief changes a pose or a state, the brief wins. "
            f"{PLAIN_SURFACES} {ONE_CANVAS} The fisherman at the end of the pier"
        )

    def test_a_frame_of_a_character_in_a_place_composes_both(
        self, make_subject: MakeSubject
    ) -> None:
        both = {**FRAME_ASSET, "depends_on": ["harbour-plate", "fisherman-ref"]}
        edits = {"assets": lambda old: [*old, both], "shots[1].first_frame": "frame-1"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert "Compose what they show into the one moment" in prompt
        assert "exactly as designed" not in prompt

    def test_it_is_not_lit_like_a_plate_even_when_it_names_a_subject(
        self, make_subject: MakeSubject
    ) -> None:
        named = {**FRAME_ASSET, "subject_id": "fisherman"}
        edits = {"assets": lambda old: [*old, named], "shots[1].first_frame": "frame-1"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert EVEN_LIGHT not in prompt

    def test_it_is_not_held_empty_when_it_names_a_place(self, make_subject: MakeSubject) -> None:
        named = {**FRAME_ASSET, "subject_id": "harbour"}
        edits = {"assets": lambda old: [*old, named], "shots[1].first_frame": "frame-1"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert EMPTY_PLACE not in prompt

    def test_it_is_no_reference_of_the_shots_that_show_the_subject_it_names(
        self, make_subject: MakeSubject
    ) -> None:
        named = {**FRAME_ASSET, "subject_id": "fisherman"}
        edits = {"assets": lambda old: [*old, named], "shots[1].first_frame": "frame-1"}
        plan = plan_of(make_subject, edits)

        sent = request(plan, "s03")["input"]["image_urls"]

        assert sent == ["@ref:harbour-plate", "@ref:fisherman-ref"]


class TestTheFrameOfAShotThatShowsAFace:
    FRAMING = "Frame the picture from the waist up, the whole face clearly seen."
    IDENTITY = "The fisherman: male, late 50s, short grey hair under a dark wool cap"
    LIGHT = "Let a soft light of the scene fall on the fisherman's face so its features read"

    def test_it_asks_for_the_framing_the_people_and_the_light_in_the_order_of_the_profile(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, ON_FRAME), "frame-1")["input"]["prompt"]

        places = [prompt.index(each) for each in (self.FRAMING, self.IDENTITY, self.LIGHT)]
        assert places == sorted(places)
        assert prompt.index("Soft dawn light and low mist") in range(places[1], places[2])

    def test_a_closer_size_holds_the_frame_tighter(self, make_subject: MakeSubject) -> None:
        edits = {**ON_FRAME, "shots[1].camera.size": "close-up"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert "Frame the picture on the head and shoulders, the whole face clearly seen." in prompt

    def test_a_wide_size_leaves_the_framing_to_the_brief_and_still_lights_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].camera.size": "wide"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert "Frame the picture" not in prompt
        assert self.LIGHT in prompt

    def test_a_character_with_his_back_to_the_lens_is_described_and_neither_framed_nor_lit(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].staging.subjects[0].facing": "away"}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert self.IDENTITY in prompt
        assert "Frame the picture" not in prompt
        assert "features read" not in prompt

    def test_a_place_with_no_light_written_gets_the_face_lit_from_the_front(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "locations[0].lighting": None}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert "Light the fisherman's face from the front so its features read" in prompt

    def test_the_look_the_shot_wears_dresses_the_person_in_the_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, **LOOKS, "shots[1].looks": [TOWN["id"]]}

        prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]

        assert "The fisherman: male, late 50s, combed back, no cap, dark wool suit" in prompt

    def test_a_plate_that_is_no_frame_says_none_of_it(self, make_subject: MakeSubject) -> None:
        prompt = request(plan_of(make_subject, ON_FRAME), "fisherman-ref")["input"]["prompt"]

        assert "Frame the picture" not in prompt
        assert "features read" not in prompt
        assert EVEN_LIGHT in prompt


class TestWhatCannotBeExported:
    def test_a_name_that_is_no_asset_is_a_problem_and_the_shot_is_not_made(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"shots[1].first_frame": "frame-9"})

        assert problem_lines(plan)[0] == "shots[1].first_frame: names frame-9, which is no asset"
        assert "s02" not in ids(plan)

    def test_a_frame_that_cannot_be_drawn_is_a_problem_of_the_shot_too(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "assets[2].brief": None}

        assert any(
            line.startswith("shots[1].first_frame: frame-1 has no picture to start from")
            for line in problem_lines(plan_of(make_subject, edits))
        )

    def test_a_frame_and_a_continuation_are_a_problem(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**WITH_FRAME, "shots[2].first_frame": "frame-1"})

        assert problem_lines(plan) == [
            "shots[2].transition: a shot that opens on a first frame cannot also continue the "
            "clip before it"
        ]
        assert "s03" not in ids(plan)

    @pytest.mark.parametrize("profile", ["seedance-2.5@1", "h3-max@1"])
    def test_every_shipped_generator_takes_the_frame(
        self, make_subject: MakeSubject, profile: str
    ) -> None:
        edits = {**ON_FRAME, "brief.generator_profile": profile, "brief.resolution": "720p"}
        if profile == "h3-max@1":
            edits["brief.resolution"] = "768p"

        assert problem_lines(plan_of(make_subject, edits)) == []
