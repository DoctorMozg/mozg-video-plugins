"""A first or last frame at a medium close-up or closer sends the pictures of its people before
the place plate and says the camera is close, since an edit keeps the camera of its first picture.
"""

from __future__ import annotations

import re

import pytest
from close_frame_docs import (
    BOAT_SHEET,
    BOTH_PEOPLE,
    FISHERMAN,
    FRONT_VIEW,
    FRONT_VIEW_OF_THE_FISHERMAN,
    MARA_SHEET,
    NOBODY_IN_SHOT,
    PLACE,
    PLACE_FIRST,
    PROP_SHEET,
    ends_on,
    opens_on,
    sized,
)
from dramakit.catalog import Catalog
from dramakit.contract_schema import bundled_contract
from dramakit.profile_values import ImagePart
from export_docs import (
    Json,
    MakeSubject,
    adding,
    plan_of,
    request,
    waits_for_later,
    waits_wrongly,
    with_profile,
)
from face_view_docs import combined

CLOSE_SIZES = [
    "medium close-up",
    "close-up",
    "extreme close-up",
    "Close-Up",
    " Medium  close up ",
]
OTHER_SIZES = ["medium", "wide", "extreme wide", "", None]
SENTENCE = re.compile(r"The camera is close[^.]*\.")
NEGATION = re.compile(r"\b(?:not|no|never|without|nothing|none|nor|neither)\b|n't", re.IGNORECASE)
# The requests of the harbour package that no frame of shot s02 feeds.
UNTOUCHED = ("harbour-plate", "fisherman-ref", "s01", "s03", "s04")
FISHERMAN_CLOSE = (
    "The camera is close: the fisherman fills the frame, and the place picture is only the "
    "background."
)
PICTURES = (
    "Image 1 is the character reference of the fisherman, used only for the face, hair, build "
    "and clothes of the person. Image 2 is the location plate of Fishing harbour, used only "
    "for the layout, materials, colours and light of the place."
)


def drawn(make_subject: MakeSubject, *edits: Json, frame: str = "frame-1") -> Json:
    return request(plan_of(make_subject, combined(*edits)), frame)


def pictures_of(make_subject: MakeSubject, *edits: Json, frame: str = "frame-1") -> list[str]:
    sent = drawn(make_subject, *edits, frame=frame)["input"]["image_urls"]
    assert isinstance(sent, list)
    return sent


def prompt_of(make_subject: MakeSubject, *edits: Json, frame: str = "frame-1") -> str:
    return str(drawn(make_subject, *edits, frame=frame)["input"]["prompt"])


class TestAFirstFrameHeldClose:
    @pytest.mark.parametrize("size", CLOSE_SIZES)
    def test_the_person_goes_before_the_place_plate(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        assert pictures_of(make_subject, opens_on(*PLACE_FIRST), sized(size)) == [FISHERMAN, PLACE]

    def test_the_prompt_numbers_the_pictures_in_the_order_sent(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, opens_on(*PLACE_FIRST), sized("close-up"))

        assert PICTURES in prompt

    def test_it_still_waits_for_both_plates(self, make_subject: MakeSubject) -> None:
        sent = drawn(make_subject, opens_on(*PLACE_FIRST), sized("close-up"))

        assert sorted(sent["depends_on"]) == ["fisherman-ref", "harbour-plate"]


class TestALastFrameHeldClose:
    @pytest.mark.parametrize("size", CLOSE_SIZES)
    def test_the_person_goes_before_the_place_plate(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        sent = pictures_of(make_subject, ends_on(*PLACE_FIRST), sized(size), frame="frame-2")

        assert sent == [FISHERMAN, PLACE]

    def test_a_last_frame_that_edits_the_first_frame_keeps_it_as_picture_1(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (ends_on("frame-1", "harbour-plate", "fisherman-ref"), sized("close-up"))

        sent = drawn(make_subject, *edits, frame="frame-2")

        assert sent["input"]["image_urls"] == ["@ref:frame-1", FISHERMAN, PLACE]
        assert "Keep the place, light, framing and people of Image 1" in sent["input"]["prompt"]
        assert "The camera is close" not in sent["input"]["prompt"]


class TestOtherSizesKeepTheOrder:
    @pytest.mark.parametrize("size", OTHER_SIZES)
    def test_a_first_frame_keeps_the_order_of_its_depends_on(
        self, make_subject: MakeSubject, size: str | None
    ) -> None:
        assert pictures_of(make_subject, opens_on(*PLACE_FIRST), sized(size)) == [PLACE, FISHERMAN]

    @pytest.mark.parametrize("size", OTHER_SIZES)
    def test_a_last_frame_keeps_the_order_of_its_depends_on(
        self, make_subject: MakeSubject, size: str | None
    ) -> None:
        sent = pictures_of(make_subject, ends_on(*PLACE_FIRST), sized(size), frame="frame-2")

        assert sent == [PLACE, FISHERMAN]

    def test_a_shot_with_no_camera_keeps_the_order(self, make_subject: MakeSubject) -> None:
        edits = (opens_on(*PLACE_FIRST), {"shots[1].camera": None})

        assert pictures_of(make_subject, *edits) == [PLACE, FISHERMAN]


class TestFramesWithNothingToMove:
    def test_a_frame_with_no_picture_of_a_person_keeps_the_place_plate(
        self, make_subject: MakeSubject
    ) -> None:
        assert pictures_of(make_subject, opens_on("harbour-plate"), sized("close-up")) == [PLACE]

    def test_a_frame_with_no_place_plate_keeps_the_person(self, make_subject: MakeSubject) -> None:
        sent = drawn(make_subject, opens_on("fisherman-ref"), sized("close-up"))

        assert sent["input"]["image_urls"] == [FISHERMAN]
        assert "The camera is close" not in sent["input"]["prompt"]

    def test_a_frame_that_starts_from_nothing_sends_no_picture_and_no_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        sent = drawn(make_subject, opens_on(), sized("close-up"))

        assert "image_urls" not in sent["input"]
        assert "The camera is close" not in sent["input"]["prompt"]

    def test_a_person_who_is_already_first_stays_first(self, make_subject: MakeSubject) -> None:
        sent = pictures_of(
            make_subject, opens_on("fisherman-ref", "harbour-plate"), sized("close-up")
        )

        assert sent == [FISHERMAN, PLACE]


class TestSeveralPeople:
    def test_they_keep_their_own_order_among_themselves(self, make_subject: MakeSubject) -> None:
        edits = (BOTH_PEOPLE, opens_on("mara-ref", "harbour-plate", "fisherman-ref"))

        sent = pictures_of(make_subject, *edits, sized("close-up"))

        assert sent == [MARA_SHEET, FISHERMAN, PLACE]

    def test_the_order_of_the_package_is_kept_whichever_it_is(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (BOTH_PEOPLE, opens_on("harbour-plate", "fisherman-ref", "mara-ref"))

        sent = pictures_of(make_subject, *edits, sized("close-up"))

        assert sent == [FISHERMAN, MARA_SHEET, PLACE]

    def test_the_sentence_names_them_all_and_says_fill(self, make_subject: MakeSubject) -> None:
        edits = (BOTH_PEOPLE, opens_on(*PLACE_FIRST, "mara-ref"), sized("close-up"))

        sentence = SENTENCE.search(prompt_of(make_subject, *edits))

        assert sentence is not None
        assert sentence.group().startswith(
            "The camera is close: the fisherman and Mara fill the frame"
        )


class TestWhatIsAPictureOfAPerson:
    def test_the_face_view_of_the_person_goes_with_the_sheet(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (opens_on(*PLACE_FIRST), FRONT_VIEW_OF_THE_FISHERMAN, sized("close-up"))

        assert pictures_of(make_subject, *edits) == [FISHERMAN, FRONT_VIEW, PLACE]

    def test_the_picture_of_a_prop_stays_behind_the_place_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (
            adding("assets", BOAT_SHEET),
            opens_on("harbour-plate", "boat-sheet", "fisherman-ref"),
        )

        sent = pictures_of(make_subject, *edits, sized("close-up"))

        assert sent == [FISHERMAN, PLACE, PROP_SHEET]


class TestTheFramingSentence:
    @pytest.mark.parametrize("size", CLOSE_SIZES)
    def test_a_close_first_frame_says_it_once_with_the_place_as_the_background(
        self, make_subject: MakeSubject, size: str
    ) -> None:
        prompt = prompt_of(make_subject, opens_on(*PLACE_FIRST), sized(size))

        assert prompt.count(FISHERMAN_CLOSE) == 1

    def test_a_close_last_frame_says_it_too(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, ends_on(*PLACE_FIRST), sized("close-up"), frame="frame-2")

        assert prompt.count(FISHERMAN_CLOSE) == 1

    @pytest.mark.parametrize("size", OTHER_SIZES)
    def test_no_other_size_says_it(self, make_subject: MakeSubject, size: str | None) -> None:
        prompt = prompt_of(make_subject, opens_on(*PLACE_FIRST), sized(size))

        assert "The camera is close" not in prompt
        assert "only the background" not in prompt

    def test_a_close_frame_that_holds_no_face_still_says_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (
            opens_on(*PLACE_FIRST),
            sized("close-up"),
            {"shots[1].staging.subjects[0].facing": "away"},
        )

        assert FISHERMAN_CLOSE in prompt_of(make_subject, *edits)

    def test_a_close_frame_that_shows_nobody_says_the_subject_fills_the_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (opens_on(*PLACE_FIRST), sized("close-up"), NOBODY_IN_SHOT)

        prompt = prompt_of(make_subject, *edits)

        assert "The camera is close: the subject fills the frame, and the place picture" in prompt

    @pytest.mark.parametrize("size", ["close-up", "extreme close-up"])
    def test_it_holds_no_negation(self, make_subject: MakeSubject, size: str) -> None:
        sentence = SENTENCE.search(prompt_of(make_subject, opens_on(*PLACE_FIRST), sized(size)))

        assert sentence is not None
        assert NEGATION.search(sentence.group()) is None

    def test_it_stands_after_the_framing_and_before_the_identity(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, opens_on(*PLACE_FIRST), sized("close-up"))

        places = [
            prompt.index(each)
            for each in ("Frame the picture", "The camera is close", "The fisherman: male")
        ]
        assert places == sorted(places)

    def test_a_profile_that_leaves_the_part_out_gets_no_sentence_and_the_same_order(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        parts = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.FRAMING)
        catalog = with_profile(shipped_catalog, "images", prompt_parts=parts)
        edits = combined(opens_on(*PLACE_FIRST), sized("close-up"))

        sent = request(plan_of(make_subject, edits, catalog=catalog), "frame-1")["input"]

        assert "The camera is close" not in sent["prompt"]
        assert sent["image_urls"] == [FISHERMAN, PLACE]


class TestWhatDependsOnTheOrder:
    def test_every_marker_still_names_a_request_that_comes_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ends_on(*PLACE_FIRST, opened_from=tuple(PLACE_FIRST)), sized("close-up"))
        plan = plan_of(make_subject, edits)

        assert (waits_wrongly(plan), waits_for_later(plan)) == ([], [])

    def test_the_frame_still_shows_the_pictures_of_each_person_by_name(
        self, make_subject: MakeSubject
    ) -> None:
        edits = (
            BOTH_PEOPLE,
            opens_on("harbour-plate", "mara-ref", "fisherman-ref"),
            sized("close-up"),
        )

        people = drawn(make_subject, *edits)["shows"]["people"]

        assert {each["name"]: each["references"] for each in people} == {
            "The fisherman": [FISHERMAN],
            "Mara": [MARA_SHEET],
        }

    def test_the_take_on_the_frame_still_names_the_pictures_the_frame_was_drawn_from(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(opens_on(*PLACE_FIRST), sized("close-up")))

        [person] = request(plan, "s02")["shows"]["people"]

        assert person["references"] == [FISHERMAN]

    @pytest.mark.parametrize("frame", ["frame-1", "frame-2"])
    def test_the_plan_still_holds_to_the_contract(
        self, make_subject: MakeSubject, frame: str
    ) -> None:
        edits = combined(ends_on(*PLACE_FIRST, opened_from=tuple(PLACE_FIRST)), sized("close-up"))
        plan = plan_of(make_subject, edits)

        assert bundled_contract("generation-plan").validate(plan.document) == []
        assert request(plan, frame)["input"]["image_urls"] == [FISHERMAN, PLACE]


class TestPlatesAndTakesAreUnchanged:
    def test_no_plate_and_no_other_shot_changes_when_a_frame_is_held_close(
        self, make_subject: MakeSubject
    ) -> None:
        wide = plan_of(make_subject, combined(opens_on(*PLACE_FIRST), sized("wide")))
        close = plan_of(make_subject, combined(opens_on(*PLACE_FIRST), sized("close-up")))

        assert [request(close, each) for each in UNTOUCHED] == [
            request(wide, each) for each in UNTOUCHED
        ]

    def test_a_close_take_that_sends_references_sends_no_wide_place_plate(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, sized("close-up", shot=2)), "s03")

        assert sent["input"]["image_urls"] == [FISHERMAN]

    def test_a_close_take_on_a_frame_still_sends_the_frame_alone(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(
            plan_of(make_subject, combined(opens_on(*PLACE_FIRST), sized("close-up"))), "s02"
        )

        assert sent["input"]["image_url"] == "@ref:frame-1"
        assert "image_urls" not in sent["input"]
