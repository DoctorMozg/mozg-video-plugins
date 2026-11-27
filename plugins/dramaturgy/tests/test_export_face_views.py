"""The face view of a staged character in the generation plan: a first frame starts from it, and a
shot that takes references sends it beside the plates, where it fits.
"""

from __future__ import annotations

import pytest
from dramakit.catalog import Catalog
from dramakit.profile_values import ReferenceCounts
from export_docs import (
    MARA,
    MARA_PLATE,
    Json,
    MakeSubject,
    adding,
    ids,
    plan_of,
    problem_lines,
    request,
    with_profile,
)
from face_view_docs import (
    REFERENCE_SHOT,
    combined,
    face_view,
    turned,
    view_marker,
    with_views,
)
from frame_docs import FRAME_ASSET, ON_FRAME, WITH_FRAME

ALL_VIEWS = ("front", "three_quarter_left", "three_quarter_right", "profile_left", "profile_right")
SHEET = "@ref:fisherman-ref"
PLATE = "@ref:harbour-plate"
FULL_OF_PICTURES = "it already sends 2 pictures, the most seedance-2.5 takes"


def frame_of(make_subject: MakeSubject, *edits: Json) -> Json:
    sent: Json = request(plan_of(make_subject, combined(ON_FRAME, *edits)), "frame-1")["input"]
    return sent


def take_of(make_subject: MakeSubject, *edits: Json) -> Json:
    sent: Json = request(plan_of(make_subject, combined(*edits)), "s03")["input"]
    return sent


# Mara stands in shot s03 beside the fisherman, facing left, and has a view of her own.
WITH_MARA_TAKING: Json = combined(
    adding("characters", MARA),
    adding("assets", MARA_PLATE, face_view("three_quarter_left", of="mara", sheet="mara-ref")),
    {
        "shots[2].characters": ["fisherman", "mara"],
        "shots[2].staging.subjects": lambda old: [
            *old,
            {"id": "mara", "screen": "center", "facing": "left"},
        ],
    },
)


def limited(catalog: Catalog, **limits: int) -> Catalog:
    counts = {"images": 30, "videos": 10, "audios": 10, "files": 50, **limits}
    return with_profile(catalog, "generators", reference_counts=ReferenceCounts(**counts))


class TestAFirstFrameStartsFromTheFaceTheShotShows:
    def test_the_view_of_the_way_the_fisherman_faces_goes_behind_the_sheet(
        self, make_subject: MakeSubject
    ) -> None:
        sent = frame_of(make_subject, with_views(*ALL_VIEWS))

        assert sent["image_urls"] == [SHEET, view_marker("three_quarter_right")]
        assert (
            "Image 2 is the three-quarter face view of the fisherman, used only for the face"
            in sent["prompt"]
        )

    def test_the_request_still_waits_only_for_the_requests_that_make_its_pictures(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, with_views(*ALL_VIEWS)))

        assert request(plan, "frame-1")["depends_on"] == ["fisherman-ref"]
        assert ids(plan).count("frame-1") == 1
        assert not [name for name in ids(plan) if "three_quarter" in name]

    def test_a_face_to_the_lens_starts_from_the_front_view(self, make_subject: MakeSubject) -> None:
        sent = frame_of(make_subject, with_views(*ALL_VIEWS), turned("camera"))

        assert sent["image_urls"] == [SHEET, view_marker("front")]
        assert (
            "Image 2 is the front face view of the fisherman, used only for the face"
            in sent["prompt"]
        )

    def test_a_profile_starts_from_the_profile_view_when_there_is_one(
        self, make_subject: MakeSubject
    ) -> None:
        sent = frame_of(make_subject, with_views(*ALL_VIEWS), turned("left", "profile"))

        assert sent["image_urls"] == [SHEET, view_marker("profile_left")]
        assert "the profile face view of the fisherman" in sent["prompt"]

    def test_a_profile_with_no_profile_view_starts_from_the_three_quarter_view_of_its_side(
        self, make_subject: MakeSubject
    ) -> None:
        views = with_views("front", "three_quarter_left", "three_quarter_right", "profile_right")
        sent = frame_of(make_subject, views, turned("left", "profile"))

        assert sent["image_urls"] == [SHEET, view_marker("three_quarter_left")]

    @pytest.mark.parametrize(
        "staging",
        [turned("away"), turned("right", "back")],
        ids=["facing away", "turned to the back"],
    )
    def test_a_face_that_is_not_seen_starts_from_the_sheet_alone(
        self, make_subject: MakeSubject, staging: Json
    ) -> None:
        sent = frame_of(make_subject, with_views(*ALL_VIEWS), staging)

        assert sent["image_urls"] == [SHEET]
        assert "face view" not in sent["prompt"]

    def test_a_character_with_no_face_view_starts_from_the_sheet_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert frame_of(make_subject)["image_urls"] == [SHEET]

    def test_a_view_the_frame_lists_itself_is_sent_once_and_where_it_was_listed(
        self, make_subject: MakeSubject
    ) -> None:
        listed = {
            "assets": lambda old: [
                *old[:-1],
                {**old[-1], "depends_on": ["fisherman-ref", "fisherman-ref-three_quarter_right"]},
            ]
        }
        sent = frame_of(make_subject, with_views("three_quarter_right"), listed)

        assert sent["image_urls"] == [SHEET, view_marker("three_quarter_right")]
        assert sent["prompt"].count("face view") == 1

    def test_a_frame_that_no_shot_opens_has_no_face_to_show(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(WITH_FRAME, with_views(*ALL_VIEWS)))

        assert request(plan, "frame-1")["input"]["image_urls"] == [SHEET]

    def test_a_frame_that_two_shots_open_takes_the_view_of_the_one_that_plays_first(
        self, make_subject: MakeSubject
    ) -> None:
        later = {
            "shots[3].first_frame": "frame-1",
            "shots[3].staging.subjects": lambda old: [
                *old,
                {"id": "fisherman", "screen": "left", "facing": "left"},
            ],
        }
        sent = frame_of(make_subject, with_views(*ALL_VIEWS), later)

        assert sent["image_urls"] == [SHEET, view_marker("three_quarter_right")]

    def test_a_view_with_no_file_is_a_problem_of_the_asset_and_the_frame_goes_without_it(
        self, make_subject: MakeSubject
    ) -> None:
        views = with_views("three_quarter_right")
        no_file = {"assets": lambda old: [*old[:-1], {**old[-1], "file": None}]}
        plan = plan_of(make_subject, combined(ON_FRAME, views, no_file))

        assert request(plan, "frame-1")["input"]["image_urls"] == [SHEET]
        assert any("needs a file" in line for line in problem_lines(plan))

    def test_a_frame_of_a_package_with_no_face_view_is_made_as_it_was(
        self, make_subject: MakeSubject
    ) -> None:
        plain = plan_of(make_subject, ON_FRAME)
        viewed = plan_of(make_subject, combined(ON_FRAME, with_views(*ALL_VIEWS), turned("away")))

        assert problem_lines(viewed) == problem_lines(plain)
        assert request(viewed, "frame-1")["input"]["image_urls"] == ["@ref:fisherman-ref"]
        assert FRAME_ASSET["depends_on"] == ["fisherman-ref"]


class TestAShotThatTakesReferencesSendsTheFaceView:
    def test_the_view_comes_behind_the_plates_and_the_prompt_names_it(
        self, make_subject: MakeSubject
    ) -> None:
        sent = take_of(make_subject, with_views(*ALL_VIEWS))

        assert sent["image_urls"] == [PLATE, SHEET, view_marker("three_quarter_right")]
        assert "The fisherman's identity comes only from @Image2 and @Image3" in sent["prompt"]

    def test_the_view_is_the_one_of_the_way_the_character_is_turned(
        self, make_subject: MakeSubject
    ) -> None:
        sent = take_of(
            make_subject, with_views(*ALL_VIEWS), turned("left", "profile", shot=REFERENCE_SHOT)
        )

        assert sent["image_urls"][-1] == view_marker("profile_left")

    def test_a_face_that_is_not_seen_gets_no_view(self, make_subject: MakeSubject) -> None:
        sent = take_of(make_subject, with_views(*ALL_VIEWS), turned("away", shot=REFERENCE_SHOT))

        assert sent["image_urls"] == [PLATE, SHEET]

    def test_a_face_out_of_frame_gets_no_view_not_even_the_stand_in(
        self, make_subject: MakeSubject
    ) -> None:
        # A fingertip shot: the A/B export of a real film sent the front view with the hand.
        cut_off = {"shots[2].staging.subjects[0].face": "out_of_frame"}
        sent = take_of(make_subject, with_views("front"), cut_off)

        # The wide plate stays out of a tight shot too, so no picture is sent at all.
        assert "image_urls" not in sent
        assert "face view" not in sent["prompt"]

    def test_a_cut_off_face_with_no_sheet_still_gets_no_view(
        self, make_subject: MakeSubject
    ) -> None:
        cut_off = {"shots[2].staging.subjects[0].face": "out_of_frame"}
        no_sheet = {"assets": lambda old: [old[0], *old[2:]]}
        sent = take_of(make_subject, with_views("front"), cut_off, no_sheet)

        assert "image_urls" not in sent

    def test_a_shot_that_stages_no_character_sends_no_view(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, with_views(*ALL_VIEWS))

        assert request(plan, "s01")["input"]["image_urls"] == [PLATE]
        assert request(plan, "s04")["input"]["image_urls"] == [PLATE]

    def test_a_shot_on_a_first_frame_sends_no_reference_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, with_views(*ALL_VIEWS)))

        assert "image_urls" not in request(plan, "s02")["input"]

    def test_a_character_with_no_plate_is_still_sent_the_view(
        self, make_subject: MakeSubject
    ) -> None:
        no_sheet = {"assets": lambda old: [old[0], *old[2:]]}
        sent = take_of(make_subject, with_views("three_quarter_right"), no_sheet)

        assert sent["image_urls"] == [PLATE, view_marker("three_quarter_right")]
        assert "The fisherman's identity comes only from @Image2" in sent["prompt"]

    def test_two_characters_each_get_the_view_of_their_own_and_the_prompt_names_each(
        self, make_subject: MakeSubject
    ) -> None:
        sent = take_of(make_subject, with_views("three_quarter_right"), WITH_MARA_TAKING)

        assert sent["image_urls"] == [
            PLATE,
            SHEET,
            "@ref:mara-ref",
            view_marker("three_quarter_right"),
            view_marker("three_quarter_left", sheet="mara-ref"),
        ]
        assert "The fisherman's identity comes only from @Image2 and @Image4" in sent["prompt"]
        assert "Mara's identity comes only from @Image3 and @Image5" in sent["prompt"]


class TestWhenThereIsNoRoomForTheView:
    def test_a_view_that_would_pass_the_picture_limit_is_left_out_and_the_plates_stay(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        plan = plan_of(
            make_subject,
            with_views("three_quarter_right"),
            catalog=limited(shipped_catalog, images=2),
        )

        assert request(plan, "s03")["input"]["image_urls"] == [PLATE, SHEET]
        # Shot s02 stages the fisherman too, and it is as full.
        assert [(part.path, part.reason) for part in plan.left_out] == [
            ("assets[2]", f"not sent with shot {shot}: {FULL_OF_PICTURES}")
            for shot in ("s02", "s03")
        ]
        assert not [line for line in problem_lines(plan) if "references" in line]

    def test_a_view_that_just_fits_the_picture_limit_is_sent(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        plan = plan_of(
            make_subject,
            with_views("three_quarter_right"),
            catalog=limited(shipped_catalog, images=3),
        )

        assert request(plan, "s03")["input"]["image_urls"][-1] == view_marker("three_quarter_right")
        assert plan.left_out == ()

    def test_a_view_that_would_pass_the_file_limit_is_left_out_with_that_reason(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # The two plates and the end of the clip before are three files.
        plan = plan_of(
            make_subject,
            with_views("three_quarter_right"),
            catalog=limited(shipped_catalog, files=3),
        )

        assert [part.reason for part in plan.left_out] == [
            "not sent with shot s03: it already sends 3 reference files, "
            "the most seedance-2.5 takes"
        ]

    def test_of_two_views_the_one_that_does_not_fit_is_left_out_and_the_other_stays(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        plan = plan_of(
            make_subject,
            combined(with_views("three_quarter_right"), WITH_MARA_TAKING),
            catalog=limited(shipped_catalog, images=4),
        )

        sent = request(plan, "s03")["input"]["image_urls"]
        assert sent[-1] == view_marker("three_quarter_right")
        assert [part.path for part in plan.left_out] == ["assets[4]"]
