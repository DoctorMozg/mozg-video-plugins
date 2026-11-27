"""A shot that ends on a picture in the generation plan: the picture goes beside the first frame,
the request waits for the request that makes it, and a picture of another shot adds no request.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from export_docs import (
    LIP_SYNC,
    Json,
    MakeSubject,
    ids,
    plan_of,
    problem_lines,
    problems_at,
    request,
)
from face_view_docs import combined
from frame_docs import ON_FRAME
from last_frame_docs import ENDS_ON_AN_EDIT, ENDS_ON_PLATES, ENDS_ON_THE_NEXT_FRAME, H3

USER_LAST_FRAME: Json = {
    "assets": lambda old: [
        *old,
        {"id": "frame-2", "kind": "last frame", "source": "user", "file": "frames/closing.png"},
    ],
    "shots[1].last_frame": "frame-2",
}


class TestTheRequestOfAShotThatEndsOnAnEdit:
    def test_the_last_frame_goes_in_the_end_image_field_beside_the_first_frame(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, ENDS_ON_AN_EDIT), "s02")

        assert sent["endpoint"] == "bytedance/seedance-2.5/image-to-video"
        assert (sent["input"]["image_url"], sent["input"]["end_image_url"]) == (
            "@ref:frame-1",
            "@ref:frame-2",
        )

    def test_it_waits_for_the_first_frame_and_for_the_edit(self, make_subject: MakeSubject) -> None:
        sent = request(plan_of(make_subject, ENDS_ON_AN_EDIT), "s02")

        assert sent["depends_on"] == ["frame-1", "frame-2"]

    def test_the_edit_is_made_after_the_frame_it_starts_from_and_before_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        order = ids(plan_of(make_subject, ENDS_ON_AN_EDIT))

        assert order.index("frame-1") < order.index("frame-2") < order.index("s02")

    def test_h3_max_writes_the_same_pair_and_no_aspect(self, make_subject: MakeSubject) -> None:
        sent = request(plan_of(make_subject, {**ENDS_ON_AN_EDIT, **H3}), "s02")

        assert sent["endpoint"] == "minimax/h3-max/image-to-video"
        assert sent["input"] == {
            "prompt": sent["input"]["prompt"],
            "prompt_expansion_mode": "disabled",
            "image_url": "@ref:frame-1",
            "end_image_url": "@ref:frame-2",
            "resolution": "768P",
            "duration": 4,
        }

    def test_a_shot_without_a_last_frame_sends_no_end_image(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, ENDS_ON_AN_EDIT), "s01")

        assert "end_image_url" not in sent["input"]

    def test_a_shot_on_a_first_frame_alone_sends_no_end_image(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, ON_FRAME), "s02")

        assert "end_image_url" not in sent["input"]
        assert sent["depends_on"] == ["frame-1"]


class TestTheOtherTwoForms:
    def test_the_first_frame_of_the_next_shot_is_sent_as_it_is_and_makes_no_request_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ENDS_ON_THE_NEXT_FRAME)

        assert request(plan, "s02")["input"]["end_image_url"] == "@ref:frame-3"
        assert ids(plan).count("frame-3") == 1
        assert request(plan, "s03")["input"]["image_url"] == "@ref:frame-3"

    def test_the_shot_waits_for_the_first_frame_of_the_next_one(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ENDS_ON_THE_NEXT_FRAME)

        assert request(plan, "s02")["depends_on"] == ["frame-1", "frame-3"]
        assert ids(plan).index("frame-3") < ids(plan).index("s02")

    def test_a_picture_drawn_from_the_plates_is_its_own_request_after_them(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ENDS_ON_PLATES)

        assert request(plan, "frame-2")["depends_on"] == ["harbour-plate", "fisherman-ref"]
        assert request(plan, "s02")["input"]["end_image_url"] == "@ref:frame-2"
        assert request(plan, "s02")["depends_on"] == ["frame-1", "frame-2"]

    def test_a_picture_the_user_supplies_is_a_file_and_waits_for_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, USER_LAST_FRAME))

        sent = request(plan, "s02")
        assert sent["input"]["end_image_url"] == "@file:frames/closing.png"
        assert sent["depends_on"] == ["frame-1"]
        assert "frame-2" not in ids(plan)


class TestASyncedShotThatEndsOnAPicture:
    def test_h3_max_writes_the_voice_as_target_audio_and_the_end_image_together(
        self, make_subject: MakeSubject
    ) -> None:
        # fal takes both inputs on this endpoint, but no run paired them: UNTESTED.
        plan = plan_of(make_subject, {**ENDS_ON_AN_EDIT, **LIP_SYNC, **H3})

        sent = request(plan, "s02")
        assert problem_lines(plan) == []
        assert (sent["input"]["target_audio_url"], sent["input"]["end_image_url"]) == (
            "@ref:narration_s01",
            "@ref:frame-2",
        )
        assert sent["depends_on"] == ["frame-1", "frame-2", "narration_s01"]


class TestWhatCannotBeExported:
    def test_a_name_that_is_no_asset_is_a_problem_and_the_shot_is_not_made(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, {"shots[1].last_frame": "frame-9"}))

        assert problems_at(plan, "shots[1]") == [
            "shots[1].last_frame: names frame-9, which is no asset"
        ]
        assert "s02" not in ids(plan)

    def test_a_picture_that_cannot_be_drawn_is_a_problem_of_the_shot_too(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"assets[3].brief": None})

        assert any(
            line.startswith("shots[1].last_frame: frame-2 has no picture to start from")
            for line in problems_at(plan_of(make_subject, edits), "shots[1]")
        )

    def test_a_picture_that_is_neither_a_last_frame_nor_a_first_frame_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, {"shots[1].last_frame": "fisherman-ref"}))

        assert problems_at(plan, "shots[1]") == [
            "shots[1].last_frame: fisherman-ref is neither a last frame nor the first frame of "
            "another shot"
        ]
        assert "s02" not in ids(plan)

    def test_a_last_frame_without_a_first_frame_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"shots[1].first_frame": None})

        assert problems_at(plan_of(make_subject, edits), "shots[1]") == [
            "shots[1].last_frame: a shot that ends on a last frame also opens on a first frame "
            "or on the end of a take"
        ]

    def test_a_generator_with_no_last_frame_field_is_a_problem(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        generator = next(
            each for each in shipped_catalog.profiles.generators if each.name == "seedance-2.5"
        )
        catalog = with_generator(
            shipped_catalog, request=replace(generator.request, last_frame=None)
        )

        plan = plan_of(make_subject, ENDS_ON_AN_EDIT, catalog=catalog)

        assert problems_at(plan, "shots[1]") == [
            "shots[1].last_frame: seedance-2.5 takes no last frame in a request"
        ]

    @pytest.mark.parametrize("edits", [ENDS_ON_AN_EDIT, ENDS_ON_THE_NEXT_FRAME, ENDS_ON_PLATES])
    @pytest.mark.parametrize("profile", ["seedance-2.5@1", "h3-max@1"])
    def test_every_shipped_generator_takes_every_form(
        self, make_subject: MakeSubject, edits: Json, profile: str
    ) -> None:
        tier = "768p" if profile == "h3-max@1" else "720p"
        plan = plan_of(
            make_subject, {**edits, "brief.generator_profile": profile, "brief.resolution": tier}
        )

        assert problem_lines(plan) == []
