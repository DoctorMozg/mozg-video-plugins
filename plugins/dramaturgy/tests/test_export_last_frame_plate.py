"""The picture a shot ends on is drawn as a first frame is: the same face view, framing by the body,
identity anchors and face light; an edit of the first frame keeps its framing and light instead.
"""

from __future__ import annotations

import pytest
from export_docs import Json, MakeSubject, ids, plan_of, problems_at, request
from face_view_docs import combined, turned, view_marker, with_views
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET, ON_FRAME
from last_frame_docs import ENDS_ON_AN_EDIT, ENDS_ON_PLATES, ENDS_ON_THE_NEXT_FRAME
from look_docs import LOOKS, TOWN

KEEPS_THE_FIRST_FRAME = (
    "Image 1 is the first frame, used only for the framing, place, light and people. "
    "Keep the place, light, framing and people of Image 1 as they are, and change only what "
    "this brief changes. "
)
COMPOSES = "Compose what they show into the one moment this brief describes"
FRAMING = "Frame the picture from the waist up, the whole face clearly seen."
IDENTITY = "The fisherman: male, late 50s, short grey hair under a dark wool cap"
LIGHT = "Let a soft light of the scene fall on the fisherman's face so its features read"
FRONT = "front face view of the fisherman"


def prompt_of(make_subject: MakeSubject, edits: Json, frame: str = "frame-2") -> str:
    return str(request(plan_of(make_subject, edits), frame)["input"]["prompt"])


class TestALastFrameThatEditsTheFirstFrame:
    def test_it_is_an_edit_of_the_first_frame_and_waits_for_it(
        self, make_subject: MakeSubject
    ) -> None:
        drawn = request(plan_of(make_subject, ENDS_ON_AN_EDIT), "frame-2")

        assert (drawn["kind"], drawn["endpoint"], drawn["depends_on"]) == (
            "image",
            "fal-ai/nano-banana-pro/edit",
            ["frame-1"],
        )
        assert drawn["input"]["image_urls"] == ["@ref:frame-1"]

    def test_its_prompt_keeps_the_first_frame_and_changes_only_what_its_brief_changes(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ENDS_ON_AN_EDIT)

        assert prompt.startswith(KEEPS_THE_FIRST_FRAME + str(LAST_FRAME_ASSET["brief"]))
        assert COMPOSES not in prompt

    def test_it_names_the_people_and_leaves_framing_and_light_to_picture_1(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ENDS_ON_AN_EDIT)

        assert [each in prompt for each in (FRAMING, IDENTITY, LIGHT)] == [False, True, False]

    def test_it_is_drawn_after_the_first_frame_whatever_the_order_of_the_assets(
        self, make_subject: MakeSubject
    ) -> None:
        reversed_assets = {
            "assets": lambda old: [*old, {**LAST_FRAME_ASSET}, {**FRAME_ASSET}],
            "shots[1].first_frame": "frame-1",
            "shots[1].last_frame": "frame-2",
        }

        order = ids(plan_of(make_subject, reversed_assets))

        assert order.index("frame-1") < order.index("frame-2")

    def test_the_face_view_of_the_shot_goes_behind_the_first_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, with_views("front"), turned("camera", "front"))

        drawn = request(plan_of(make_subject, edits), "frame-2")

        assert drawn["input"]["image_urls"] == ["@ref:frame-1", view_marker("front")]
        assert f"Image 2 is the {FRONT}, used only for the face." in str(drawn["input"]["prompt"])

    @pytest.mark.parametrize("size", ["extreme close-up", "close-up", "medium close-up", "medium"])
    def test_no_size_adds_a_framing_of_its_own(self, make_subject: MakeSubject, size: str) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"shots[1].camera.size": size})

        prompt = prompt_of(make_subject, edits)

        assert "Frame the picture" not in prompt
        assert "features read" not in prompt

    def test_a_character_with_his_back_to_the_lens_is_described_and_neither_framed_nor_lit(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"shots[1].staging.subjects[0].facing": "away"})

        prompt = prompt_of(make_subject, edits)

        assert IDENTITY in prompt
        assert "Frame the picture" not in prompt
        assert "features read" not in prompt

    def test_the_look_the_shot_wears_dresses_the_person_as_in_the_first_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, LOOKS, {"shots[1].looks": [TOWN["id"]]})

        prompt = prompt_of(make_subject, edits)

        assert "The fisherman: male, late 50s, combed back, no cap, dark wool suit" in prompt


class TestAFirstFrameIsNoEditEvenWhenItsShotEndsOnOne:
    def test_the_first_frame_of_the_shot_composes_its_pictures(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ENDS_ON_AN_EDIT, "frame-1")

        assert "Keep the place, light" not in prompt
        assert prompt.startswith("Image 1 is the character reference")


class TestALastFrameDrawnFromThePlates:
    def test_it_composes_its_pictures_into_one_moment_as_a_first_frame_does(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ENDS_ON_PLATES)

        assert COMPOSES in prompt
        assert "Keep the place, light" not in prompt

    def test_it_asks_for_the_framing_the_people_and_the_light_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ENDS_ON_PLATES)

        places = [prompt.index(each) for each in (FRAMING, IDENTITY, LIGHT)]
        assert places == sorted(places)


class TestALastFrameThatTheNextShotOpensOn:
    def test_it_is_drawn_once_as_the_first_frame_of_the_shot_that_opens_on_it(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ENDS_ON_THE_NEXT_FRAME)

        assert ids(plan).count("frame-3") == 1
        assert COMPOSES in str(request(plan, "frame-3")["input"]["prompt"])
        assert "Keep the place, light" not in str(request(plan, "frame-3")["input"]["prompt"])


class TestWhenTheFirstFrameCannotBePicture1:
    def test_a_first_frame_that_cannot_be_drawn_leaves_the_edit_without_its_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        both = {**LAST_FRAME_ASSET, "depends_on": ["frame-1", "fisherman-ref"]}
        edits = combined(
            ON_FRAME,
            {"assets": lambda old: [*old, {**both}], "shots[1].last_frame": "frame-2"},
            {"assets[2].brief": None},
        )

        plan = plan_of(make_subject, edits)

        # Image 1 would be the fisherman, not the first frame, so nothing is said to keep it.
        assert "Keep the place, light" not in str(request(plan, "frame-2")["input"]["prompt"])
        assert problems_at(plan, "assets[2]")

    @pytest.mark.parametrize("frame", ["frame-1", "frame-2"])
    def test_a_frame_that_no_shot_names_knows_no_framing(
        self, make_subject: MakeSubject, frame: str
    ) -> None:
        kind = "first frame" if frame == "frame-1" else "last frame"
        unnamed = {**FRAME_ASSET, "id": frame, "kind": kind}
        stray = {"assets": lambda old: [*old, unnamed]}

        prompt = prompt_of(make_subject, stray, frame)

        assert "Frame the picture" not in prompt
        assert "features read" not in prompt
