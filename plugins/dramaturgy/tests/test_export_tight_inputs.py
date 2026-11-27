"""A close, insert or faceless take is sent what its size shows: no wide place picture, no sheet of
a whole figure beside a face view, no screen position, and no words for what lies out of frame.
"""

from __future__ import annotations

import pytest
from close_frame_docs import PLACE_FIRST, opens_on, sized
from export_docs import Json, MakeSubject, adding, plan_of, request
from face_view_docs import combined, with_views
from insert_docs import insert_of, with_inserts

POSITION = "on the left of the frame"
WIDE_PLATE = "@ref:harbour-plate"
SHEET = "@ref:fisherman-ref"
FRONT_VIEW = "@file:media/plates/fisherman-ref-front.png"
SHOWN_LOW = "rubber boots"
BUILD = "short and stocky, a head shorter than an average man"

CLOSE: Json = {"shots[1].camera.size": "close-up"}
WITH_BUILD: Json = {"characters[0].identity_anchors.build": BUILD}
FRONT: Json = combined(with_views("front"), {"shots[1].staging.subjects[0].facing": "camera"})
FACE_OUT: Json = {"shots[1].staging.subjects[0].face": "out_of_frame"}
CLOSE_VIEW: Json = adding(
    "assets",
    {
        "id": "harbour-close",
        "kind": "location plate",
        "subject_id": "harbour",
        "brief": "The pier rail, close.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": {"side": "a", "size": "close", "angle": "eye", "faces": "the pier rail"},
    },
)
AN_INSERT: Json = with_inserts(
    insert_of(
        "s02",
        1,
        planned_s=4,
        characters=["fisherman"],
        staging={
            "camera_side": "a",
            "subjects": [{"id": "fisherman", "screen": "left", "facing": "camera"}],
        },
    )
)


def sent(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> Json:
    found: Json = request(plan_of(make_subject, edits), shot)["input"]
    return found


def prompt_of(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> str:
    return str(sent(make_subject, edits, shot)["prompt"])


def images_of(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> list[str]:
    return list(sent(make_subject, edits, shot).get("image_urls", []))


class TestScreenPosition:
    def test_a_medium_shot_says_where_the_person_stands(self, make_subject: MakeSubject) -> None:
        assert POSITION in prompt_of(make_subject, {})

    @pytest.mark.parametrize("size", ["close-up", "extreme close-up"])
    def test_a_close_shot_says_none(self, make_subject: MakeSubject, size: str) -> None:
        assert POSITION not in prompt_of(make_subject, {"shots[1].camera.size": size})

    def test_an_insert_says_none(self, make_subject: MakeSubject) -> None:
        assert POSITION not in prompt_of(make_subject, AN_INSERT, "i1")

    def test_a_shot_whose_face_is_out_of_frame_says_none(self, make_subject: MakeSubject) -> None:
        assert POSITION not in prompt_of(make_subject, FACE_OUT)

    def test_a_wide_shot_with_a_face_in_shadow_still_says_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].camera.size": "wide", "shots[1].staging.subjects[0].face": "hidden"}

        assert POSITION in prompt_of(make_subject, edits)


class TestPlaceImage:
    def test_a_medium_take_is_sent_the_place_plate(self, make_subject: MakeSubject) -> None:
        assert WIDE_PLATE in images_of(make_subject, {})

    @pytest.mark.parametrize(
        "edits", [CLOSE, FACE_OUT, AN_INSERT], ids=["close-up", "no face", "insert"]
    )
    def test_a_tight_take_is_not_sent_a_wide_plate(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        shot = "i1" if edits is AN_INSERT else "s02"
        assert WIDE_PLATE not in images_of(make_subject, edits, shot)

    def test_the_place_is_still_named_in_words(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, CLOSE)

        assert "Setting: Fishing harbour" in prompt
        assert "The setting comes only from" not in prompt

    def test_a_close_view_of_the_place_is_kept(self, make_subject: MakeSubject) -> None:
        images = images_of(make_subject, combined(CLOSE, CLOSE_VIEW))

        assert images[0] == "@ref:harbour-close"

    def test_the_plate_left_out_is_told_in_the_report(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, CLOSE)

        told = next(each.reason for each in export.left_out if "s02" in each.reason)
        assert "held tight" in told
        assert "give the place a close view or open the shot on a first frame" in told


class TestPersonImage:
    def test_a_medium_take_is_sent_the_sheet(self, make_subject: MakeSubject) -> None:
        assert SHEET in images_of(make_subject, {})

    def test_a_close_take_with_a_face_view_is_sent_the_view_and_not_the_sheet(
        self, make_subject: MakeSubject
    ) -> None:
        images = images_of(make_subject, combined(CLOSE, FRONT))

        assert FRONT_VIEW in images
        assert SHEET not in images

    def test_a_close_take_with_no_view_keeps_the_sheet_and_says_the_frame_holds_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        edits = CLOSE
        prompt = prompt_of(make_subject, edits)

        assert SHEET in images_of(make_subject, edits)
        assert "head and shoulders" in prompt

    def test_the_sheet_kept_is_told_as_a_note(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, CLOSE)

        assert any(
            "fisherman" in note.text.lower() and "face view" in note.text for note in export.notes
        )

    def test_a_take_with_no_face_is_sent_no_sheet_of_the_whole_figure(
        self, make_subject: MakeSubject
    ) -> None:
        assert SHEET not in images_of(make_subject, FACE_OUT)

    def test_a_medium_take_is_sent_the_view_beside_the_sheet(
        self, make_subject: MakeSubject
    ) -> None:
        images = images_of(make_subject, FRONT)

        assert SHEET in images
        assert FRONT_VIEW in images


class TestWhatLiesOutOfFrame:
    def test_a_medium_take_names_the_build_and_the_shoes(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, WITH_BUILD)

        assert BUILD in prompt
        assert SHOWN_LOW in prompt

    @pytest.mark.parametrize(
        "edits", [CLOSE, FACE_OUT, AN_INSERT], ids=["close-up", "no face", "insert"]
    )
    def test_a_tight_take_leaves_out_the_build_and_the_footwear(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        shot = "i1" if edits is AN_INSERT else "s02"
        prompt = prompt_of(make_subject, combined(edits, WITH_BUILD), shot)

        assert BUILD not in prompt
        assert SHOWN_LOW not in prompt
        assert "yellow oilskin coat" in prompt

    def test_a_close_take_lists_no_more_of_the_place_than_its_close_spec(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(CLOSE, {"locations[0].close_spec": "the weathered rail of the pier"})

        prompt = prompt_of(make_subject, edits)

        assert "the weathered rail of the pier" in prompt
        assert "moored fishing boats" not in prompt

    def test_a_close_take_of_a_place_with_no_close_spec_names_the_place_and_its_light_only(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, CLOSE)

        assert "Setting: Fishing harbour, dawn, low sun through thin mist" in prompt
        assert "moored fishing boats" not in prompt


class TestAFrameHeldClose:
    def test_a_close_first_frame_is_not_told_the_footwear_or_the_build(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(opens_on(*PLACE_FIRST), sized("close-up"), WITH_BUILD)

        prompt = prompt_of(make_subject, edits, "frame-1")

        assert SHOWN_LOW not in prompt
        assert BUILD not in prompt

    def test_a_medium_first_frame_is_told_both(self, make_subject: MakeSubject) -> None:
        edits = combined(opens_on(*PLACE_FIRST), sized("medium"), WITH_BUILD)

        prompt = prompt_of(make_subject, edits, "frame-1")

        assert SHOWN_LOW in prompt
        assert BUILD in prompt


class TestAFaceOutOfFrameIsNotDescribed:
    def test_the_prompt_tells_no_age_and_no_hair(self, make_subject: MakeSubject) -> None:
        assert "late 50s" not in prompt_of(make_subject, FACE_OUT)

    def test_a_shot_with_a_face_still_tells_the_age(self, make_subject: MakeSubject) -> None:
        assert "late 50s" in prompt_of(make_subject, {})
