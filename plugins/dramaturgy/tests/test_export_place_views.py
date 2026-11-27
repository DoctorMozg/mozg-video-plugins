"""The plate of a view of a place: an edit of the base plate that keeps the place and moves the
camera."""

from __future__ import annotations

import pytest
from dramakit.export_model import Export
from export_docs import (
    EMPTY_PLACE,
    Json,
    MakeSubject,
    adding,
    plan_of,
    problem_lines,
    problem_paths,
    request,
)

VIEW_BRIEF = "The harbour from the open-water side: the pier end on the left, the moored boats."
VIEW: Json = {"side": "b", "size": "wide", "angle": "eye", "faces": "the pier end"}
SIDE_B_SWAP = (
    "Left and right in the description below are as seen from side a; from this side they swap."
)


def view_plate(**view: object) -> Json:
    return {
        "id": "harbour-view-b",
        "kind": "location view",
        "subject_id": "harbour",
        "brief": VIEW_BRIEF,
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": VIEW | view,
    }


class TestAViewPlate:
    def test_it_is_an_edit_of_the_base_plate(self, make_subject: MakeSubject) -> None:
        plate = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")

        assert plate["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert plate["input"]["image_urls"] == ["@ref:harbour-plate"]
        assert plate["depends_on"] == ["harbour-plate"]

    def test_the_prompt_opens_with_the_camera_and_the_framing_in_words(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")

        assert plate["input"]["prompt"].startswith(
            "The camera stands on side b of the line of action, wide, at eye level, looking "
            "toward the pier end. The camera is far back with the whole place in view: the pier "
            "end fills the middle of the picture, the ground nearest the camera lies in the "
            "foreground and the far end of the place closes the background. "
        )
        assert plate["input"]["prompt"].endswith(EMPTY_PLACE)

    def test_the_base_plate_is_a_reference_for_materials_and_light_not_for_the_camera(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")[
            "input"
        ]["prompt"]

        assert (
            "Image 1 is the location plate of Fishing harbour, used only for the layout, "
            "materials, colours and light of the place. Use Image 1 as the reference for the "
            "materials, fittings, colours and light of this place; this is a new picture drawn "
            "from the description, with a framing, camera position and distance of its own. "
        ) in prompt
        assert "Keep the place" not in prompt
        assert "draw it again" not in prompt

    def test_the_brief_follows_the_reference_sentence(self, make_subject: MakeSubject) -> None:
        prompt = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")[
            "input"
        ]["prompt"]

        assert f"of its own. {SIDE_B_SWAP} {VIEW_BRIEF}" in prompt

    def test_the_text_of_the_whole_place_stays_out_of_the_view(
        self, make_subject: MakeSubject
    ) -> None:
        # A real film's apron view carried the cabin of the same place: its brief held the spec
        # and the light of the whole place word for word.
        whole = (
            "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour "
            "mouth"
        )
        light = "low sun through thin mist, cool shadows, warm highlights"
        plate = view_plate()
        plate["brief"] = f"The harbour mouth, close: {whole}, dawn, {light}; no people in it."
        prompt = request(plan_of(make_subject, adding("assets", plate)), "harbour-view-b")["input"][
            "prompt"
        ]

        assert "wooden pier" not in prompt
        assert "thin mist" not in prompt
        assert "The harbour mouth, close: dawn; no people in it." in prompt

    def test_a_derived_view_reads_cleanly_where_the_whole_place_was_dropped(
        self, make_subject: MakeSubject
    ) -> None:
        whole = (
            "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour "
            "mouth"
        )
        light = "low sun through thin mist, cool shadows, warm highlights"
        plate = view_plate()
        plate["brief"] = f"The same seen close from the ground: {whole}, {light}. Wet."
        prompt = request(plan_of(make_subject, adding("assets", plate)), "harbour-view-b")["input"][
            "prompt"
        ]

        assert "The place seen close from the ground. Wet." in prompt
        assert ": ." not in prompt
        assert "  " not in prompt

    def test_a_dropped_place_and_light_in_sentences_of_their_own_leave_one_full_stop(
        self, make_subject: MakeSubject
    ) -> None:
        whole = (
            "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour "
            "mouth"
        )
        light = "low sun through thin mist, cool shadows, warm highlights"
        plate = view_plate()
        plate["brief"] = f"Seen wide along the pier: {whole}. {light}. Empty, no people... still."
        prompt = request(plan_of(make_subject, adding("assets", plate)), "harbour-view-b")["input"][
            "prompt"
        ]

        assert "Seen wide along the pier. Empty, no people... still." in prompt

    def test_a_view_with_no_plate_of_its_place_to_start_from_keeps_the_whole_brief(
        self, make_subject: MakeSubject
    ) -> None:
        whole = (
            "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour "
            "mouth"
        )
        light = "low sun through thin mist, cool shadows, warm highlights"
        brief = f"The harbour seen low: {whole}, dawn, {light}."
        plan = plan_of(make_subject, {"assets[0].place_view": VIEW, "assets[0].brief": brief})

        prompt = request(plan, "harbour-plate")["input"]["prompt"]

        assert f"{whole}, dawn, {light}." in prompt

    def test_a_brief_that_is_the_views_own_words_is_kept_whole(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")[
            "input"
        ]["prompt"]

        assert VIEW_BRIEF in prompt

    def test_a_second_start_picture_is_named_after_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        plate = view_plate()
        plate["depends_on"] = ["harbour-plate", "fisherman-ref"]
        plan = plan_of(make_subject, adding("assets", plate))

        prompt = request(plan, "harbour-view-b")["input"]["prompt"]

        assert " Image 2 is the character reference of " in prompt

    def test_side_b_says_that_left_and_right_of_the_description_swap(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, adding("assets", view_plate(side="b")))

        assert SIDE_B_SWAP in request(plan, "harbour-view-b")["input"]["prompt"]

    def test_side_a_says_nothing_of_a_swap(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, adding("assets", view_plate(side="a", size="medium")))
        prompt = request(plan, "harbour-view-b")["input"]["prompt"]

        assert "swap" not in prompt
        assert prompt.startswith("The camera stands on side a of the line of action, medium, ")
        assert "The camera is at a middle distance: the pier end fills the middle" in prompt

    def test_a_close_view_fills_the_picture_with_what_it_faces(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, adding("assets", view_plate(side="a", size="close")))

        assert (
            "The camera is near: the pier end fills the middle of the picture"
            in request(plan, "harbour-view-b")["input"]["prompt"]
        )

    @pytest.mark.parametrize(
        ("view", "words"),
        [
            pytest.param({"angle": "high"}, "wide, from a high angle,", id="high"),
            pytest.param({"angle": "low"}, "wide, from a low angle,", id="low"),
            pytest.param(
                {"size": "close", "side": "a"},
                "side a of the line of action, close, at eye level,",
                id="close on side a",
            ),
        ],
    )
    def test_the_angle_and_the_size_are_said_in_words(
        self, make_subject: MakeSubject, view: Json, words: str
    ) -> None:
        plan = plan_of(make_subject, adding("assets", view_plate(**view)))

        assert words in request(plan, "harbour-view-b")["input"]["prompt"]

    def test_the_request_says_which_view_it_draws(self, make_subject: MakeSubject) -> None:
        plate = request(plan_of(make_subject, adding("assets", view_plate())), "harbour-view-b")

        assert plate["shows"]["place"]["view"] == {"side": "b", "size": "wide", "angle": "eye"}
        assert plate["shows"]["place"]["name"] == "Fishing harbour"

    def test_the_base_plate_without_a_view_shows_none(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, adding("assets", view_plate()))

        assert "view" not in request(plan, "harbour-plate")["shows"]["place"]

    def test_a_base_plate_that_is_itself_a_view_shows_it_but_is_not_an_edit(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"assets[0].place_view": VIEW})
        plate = request(plan, "harbour-plate")

        assert plate["shows"]["place"]["view"] == {"side": "b", "size": "wide", "angle": "eye"}
        assert plate["endpoint"] == "fal-ai/nano-banana-pro"
        assert "image_urls" not in plate["input"]


def view_asset(asset_id: str, side: str, size: str, angle: str) -> Json:
    return {
        "id": asset_id,
        "kind": "location view",
        "subject_id": "harbour",
        "brief": f"The harbour seen from the {asset_id} point.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": {"side": side, "size": size, "angle": angle, "faces": "the pier end"},
    }


# The harbour has its establishing plate and two views; the shots of the example are s01 wide eye
# level, s02 medium eye level and s03 wide eye level on side a, s04 wide eye level on side b.
MEDIUM_EYE = view_asset("harbour-medium", "a", "medium", "eye")
CLOSE_HIGH = view_asset("harbour-close-high", "a", "close", "high")
WIDE_B = view_asset("harbour-wide-b", "b", "wide", "eye")
WITH_VIEWS: Json = adding("assets", MEDIUM_EYE, CLOSE_HIGH, WIDE_B)
SEEN_FROM_IT = "a view of the place from the camera of this shot; do not copy people from it."


def setting_of(plan: Export, shot_id: str) -> str:
    return str(request(plan, shot_id)["input"]["image_urls"][0])


class TestAShotAndTheViewsOfItsPlace:
    @pytest.mark.parametrize(
        ("shot_id", "view"),
        [
            pytest.param("s02", "harbour-medium", id="medium eye level on side a"),
            pytest.param("s04", "harbour-wide-b", id="wide eye level on side b"),
        ],
    )
    def test_the_view_that_matches_side_size_and_angle_is_the_setting_reference(
        self, make_subject: MakeSubject, shot_id: str, view: str
    ) -> None:
        plan = plan_of(make_subject, WITH_VIEWS)

        shot = request(plan, shot_id)

        assert setting_of(plan, shot_id) == f"@ref:{view}"
        assert shot["depends_on"][0] == view
        assert view != "harbour-plate"

    def test_only_that_view_is_sent_not_the_other_plates_of_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject, WITH_VIEWS), "s02")

        assert shot["input"]["image_urls"] == ["@ref:harbour-medium", "@ref:fisherman-ref"]

    def test_the_prompt_says_the_shot_is_seen_from_the_view_not_to_ignore_its_camera(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, WITH_VIEWS), "s02")["input"]["prompt"]

        assert f"The setting comes only from @Image1, {SEEN_FROM_IT}" in prompt
        assert "camera angle" not in prompt

    def test_a_shot_that_no_view_matches_keeps_the_establishing_plate_and_todays_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, WITH_VIEWS)

        prompt = request(plan, "s01")["input"]["prompt"]

        assert setting_of(plan, "s01") == "@ref:harbour-plate"
        assert (
            "The setting comes only from @Image1; do not copy people or the camera angle" in prompt
        )

    def test_a_shot_that_names_its_view_gets_it_whatever_its_camera_says(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_VIEWS, "shots[1].place_view": "harbour-close-high"}

        plan = plan_of(make_subject, edits)

        assert setting_of(plan, "s02") == "@ref:harbour-close-high"

    def test_the_request_says_which_view_it_sends_as_the_setting(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, WITH_VIEWS)

        assert request(plan, "s02")["shows"]["place"]["view"] == {
            "side": "a",
            "size": "medium",
            "angle": "eye",
        }
        assert "view" not in request(plan, "s01")["shows"]["place"]

    def test_a_place_with_one_plate_keeps_its_prompt_and_states_no_view(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject)

        shot = request(plan, "s02")

        assert (
            "The setting comes only from @Image1; do not copy people or the camera angle"
            in (shot["input"]["prompt"])
        )
        assert "view" not in shot["shows"]["place"]

    @pytest.mark.parametrize(
        ("size", "angle", "reads_as"),
        [
            pytest.param("extreme wide", "eye level", ("wide", "eye"), id="extreme wide"),
            pytest.param("medium close-up", "eye level", ("medium", "eye"), id="medium close-up"),
            pytest.param("extreme close-up", "eye level", ("close", "eye"), id="extreme close-up"),
            pytest.param("medium", "overhead", ("medium", "high"), id="overhead"),
            pytest.param("medium", "low angle", ("medium", "low"), id="low angle"),
            pytest.param("medium", "first-person", ("medium", "eye"), id="first-person"),
        ],
    )
    def test_the_words_of_the_camera_are_read_as_the_three_sizes_and_angles(
        self, make_subject: MakeSubject, size: str, angle: str, reads_as: tuple[str, str]
    ) -> None:
        wanted = view_asset("harbour-wanted", "a", *reads_as)
        camera = {"size": size, "angle": angle, "movement": "static"}
        edits = {**adding("assets", wanted), "shots[1].camera": camera}

        plan = plan_of(make_subject, edits)

        assert setting_of(plan, "s02") == "@ref:harbour-wanted"

    def test_a_view_named_by_the_shot_that_is_no_view_of_its_place_stops_the_export(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_VIEWS, "shots[1].place_view": "fisherman-ref"}

        plan = plan_of(make_subject, edits)

        assert "shots[1].place_view" in problem_paths(plan)
        assert "names fisherman-ref, which is no view of its place" in problem_lines(plan)[0]


# The shape of the office scene of a live episode: one place, side a throughout, the establishing
# plate drawn wide from the doorway, and shots that ask for a medium and a close view of it.
OFFICE_SHOTS: Json = {
    "shots[0].camera": {"size": "wide", "angle": "low angle", "movement": "static"},
    "shots[1].camera": {"size": "medium", "angle": "eye level", "movement": "static"},
    "shots[2].camera": {"size": "close-up", "angle": "high angle", "movement": "static"},
    "shots[3].camera": {"size": "medium close-up", "angle": "eye level", "movement": "static"},
    "shots[3].staging.camera_side": "a",
}


class TestAnOfficeSceneInOneSide:
    def test_each_shot_takes_the_view_of_its_size_and_angle_and_the_wide_keeps_the_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_VIEWS, **OFFICE_SHOTS}

        plan = plan_of(make_subject, edits)

        assert [setting_of(plan, shot) for shot in ("s01", "s02", "s03", "s04")] == [
            "@ref:harbour-plate",
            "@ref:harbour-medium",
            "@ref:harbour-close-high",
            "@ref:harbour-medium",
        ]
