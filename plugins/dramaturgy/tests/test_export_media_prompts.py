"""What a first frame says of its place: at a close size its close detail, and the sources of
its light, seen from the camera of the shot the frame opens, falling on the faces.
"""

from __future__ import annotations

from dramakit.export_opening import opening_of
from dramakit.package import Light
from dramakit.package_terms import LightSide
from export_docs import Json, MakeSubject, plan_of, request
from face_view_docs import combined
from fixtures_package import MakePackage
from frame_docs import ON_BOTH_FRAMES, ON_FRAME

SUN = {"source": "low sun", "side": "left"}
LAMP = {"source": "paraffin lamp", "side": "above"}
LIT: Json = {"locations[0].light": [SUN, LAMP]}
STYLE_STAYS = "the light of the style falls on the place and the rest of the picture."
CLOSE: Json = {
    "locations[0].close_spec": "wet stone of the quay edge",
    "shots[1].camera.size": "close-up",
}
CLOSE_DETAIL = "Of the place, the picture shows only wet stone of the quay edge."


def frame_prompt(make_subject: MakeSubject, *edits: Json) -> str:
    return str(
        request(plan_of(make_subject, combined(ON_FRAME, *edits)), "frame-1")["input"]["prompt"]
    )


class TestTheFaceLightOfAFrame:
    def test_the_sources_of_the_place_fall_on_the_face(self, make_subject: MakeSubject) -> None:
        assert frame_prompt(make_subject, LIT).endswith(
            "Let the light of the scene, low sun from the left and paraffin lamp from above, fall "
            f"on the fisherman's face so its features read; {STYLE_STAYS}"
        )

    def test_the_sources_are_said_although_the_words_of_the_place_say_no_light(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = frame_prompt(make_subject, LIT, {"locations[0].lighting": None})

        assert "Let the light of the scene, low sun from the left" in prompt

    def test_a_place_with_words_and_no_source_keeps_a_soft_light_of_the_scene(
        self, make_subject: MakeSubject
    ) -> None:
        assert frame_prompt(make_subject).endswith(
            f"Let a soft light of the scene fall on the fisherman's face so its features read; "
            f"{STYLE_STAYS}"
        )


class TestTheSidesTheFrameSees:
    def test_a_shot_on_side_a_sees_the_sides_as_written(self, make_package: MakePackage) -> None:
        package = make_package(LIT)
        shot = package.shot("s02")
        assert shot is not None

        assert opening_of(package, shot).lights == (
            Light(source="low sun", side=LightSide.LEFT),
            Light(source="paraffin lamp", side=LightSide.ABOVE),
        )

    def test_a_shot_on_side_b_sees_them_turned_round(self, make_package: MakePackage) -> None:
        package = make_package(LIT)
        shot = package.shot("s04")
        assert shot is not None

        assert opening_of(package, shot).lights == (
            Light(source="low sun", side=LightSide.RIGHT),
            Light(source="paraffin lamp", side=LightSide.ABOVE),
        )

    def test_a_place_with_no_source_gives_none(self, make_package: MakePackage) -> None:
        package = make_package()
        shot = package.shot("s02")
        assert shot is not None

        assert opening_of(package, shot).lights == ()


class TestTheCloseDetailOfAFrame:
    def test_a_frame_held_close_says_the_close_detail_of_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        assert CLOSE_DETAIL in frame_prompt(make_subject, CLOSE)

    def test_a_frame_that_is_not_held_close_does_not(self, make_subject: MakeSubject) -> None:
        edits = {**CLOSE, "shots[1].camera.size": "medium close-up"}

        assert "Of the place" not in frame_prompt(make_subject, edits)

    def test_a_last_frame_that_edits_the_first_keeps_its_place_unsaid(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, combined(ON_BOTH_FRAMES, CLOSE))

        assert CLOSE_DETAIL in str(request(export, "frame-1")["input"]["prompt"])
        assert "Of the place" not in str(request(export, "frame-2")["input"]["prompt"])
