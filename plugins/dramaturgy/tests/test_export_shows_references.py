"""The pictures of the input that show a person, which the physical judge compares the face with."""

from __future__ import annotations

import pytest
from export_docs import MARA, MARA_PLATE, Json, MakeSubject, adding, plan_of, request
from face_view_docs import combined, view_marker, with_views
from frame_docs import FRAME_ASSET, ON_BOTH_FRAMES, ON_FRAME
from look_docs import DRY, LOOKS, TOWN, with_plate

SHEET = "@ref:fisherman-ref"
KEPT_SHEET = "@file:plates/fisherman.png"
KEPT: Json = {"assets[1].source": "user", "assets[1].file": "plates/fisherman.png"}
RIGHT_VIEW = view_marker("three_quarter_right")
SHOT_WITH_PROP = "s03"
SHEET_MARKER = "@ref:fisherman-ref"
BOAT_SHEET: Json = {
    "id": "boat-sheet",
    "kind": "prop sheet",
    "subject_id": "boat",
    "brief": "The small blue boat, side view.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}
# Mara stands beside the fisherman in the second shot, and its frames start from both their sheets.
BOTH_ON_FRAMES: Json = combined(
    adding("characters", MARA),
    adding("assets", MARA_PLATE),
    ON_BOTH_FRAMES,
    {
        "shots[1].characters": ["fisherman", "mara"],
        "shots[1].staging.subjects": lambda old: [
            *old,
            {"id": "mara", "screen": "right", "facing": "left"},
        ],
        "assets": lambda old: [
            {**each, "depends_on": ["fisherman-ref", "mara-ref"]}
            if each["id"] == FRAME_ASSET["id"]
            else each
            for each in old
        ],
    },
)


# Mara is listed in the second shot and the staging places only the fisherman, so she walks in.
ENTERING: Json = combined(
    adding("characters", MARA),
    adding("assets", MARA_PLATE),
    {"shots[1].characters": ["fisherman", "mara"]},
)
WEARS_TOWN: Json = {"shots[1].looks": [TOWN["id"]]}
# A first frame drawn from the place alone, which holds no picture of anyone.
FRAME_OF_THE_PLACE: Json = combined(
    ON_FRAME,
    {
        "assets": lambda old: [
            {**each, "depends_on": ["harbour-plate"]} if each["id"] == FRAME_ASSET["id"] else each
            for each in old
        ]
    },
)


def asked(make_subject: MakeSubject, request_id: str, *edits: Json) -> Json:
    return request(plan_of(make_subject, combined(*edits)), request_id)


def references_of(found: Json, who: int = 0) -> list[str] | None:
    listed: list[str] | None = found["shows"]["people"][who].get("references")
    return listed


def pictures_sent(found: Json) -> list[str]:
    sent: list[str] = found["input"]["image_urls"]
    return sent


class TestWhichPicturesAreNamed:
    def test_a_plate_the_plan_draws_is_named_by_its_request(
        self, make_subject: MakeSubject
    ) -> None:
        assert references_of(asked(make_subject, "s03")) == [SHEET]

    def test_a_plate_the_user_keeps_is_named_by_its_file(self, make_subject: MakeSubject) -> None:
        found = asked(make_subject, "s03", KEPT)

        assert references_of(found) == [KEPT_SHEET]
        assert KEPT_SHEET in pictures_sent(found)

    def test_a_look_plate_stands_for_the_sheet_in_a_shot_that_wears_the_look(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(
            make_subject, "s03", LOOKS, with_plate(TOWN), {"shots[2].looks": [TOWN["id"]]}
        )

        assert references_of(found) == ["@ref:fisherman-town-ref"]

    def test_a_look_plate_starts_from_the_sheet_of_the_person_who_wears_it(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "fisherman-town-ref", LOOKS, with_plate(TOWN))

        assert references_of(found) == [SHEET]

    def test_a_face_view_comes_behind_the_sheet(self, make_subject: MakeSubject) -> None:
        found = asked(make_subject, "s03", with_views("three_quarter_right"))

        assert references_of(found) == [SHEET, RIGHT_VIEW]
        assert {SHEET, RIGHT_VIEW} <= set(pictures_sent(found))

    def test_a_frame_starts_from_the_sheet_and_the_face_view(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "frame-1", ON_FRAME, with_views("three_quarter_right"))

        assert references_of(found) == [SHEET, RIGHT_VIEW]

    def test_a_picture_kept_under_two_assets_is_named_once(self, make_subject: MakeSubject) -> None:
        twin = {
            "id": "fisherman-twin",
            "kind": "character reference",
            "subject_id": "fisherman",
            "source": "user",
            "file": "plates/fisherman.png",
        }
        edits = combined(
            KEPT,
            adding("assets", twin),
            ON_FRAME,
            {
                "assets": lambda old: [
                    {**each, "depends_on": ["fisherman-ref", "fisherman-twin"]}
                    if each["id"] == FRAME_ASSET["id"]
                    else each
                    for each in old
                ]
            },
        )
        export = plan_of(make_subject, edits)

        assert export.ok
        assert references_of(request(export, "frame-1")) == [KEPT_SHEET]

    def test_each_person_of_a_take_has_the_pictures_of_their_own(
        self, make_subject: MakeSubject
    ) -> None:
        both = combined(
            adding("characters", MARA),
            adding("assets", MARA_PLATE),
            {"shots[2].characters": ["fisherman", "mara"]},
        )
        found = asked(make_subject, "s03", both)

        assert references_of(found, 0) == [SHEET]
        assert references_of(found, 1) == ["@ref:mara-ref"]


class TestWhatIsNoPictureOfAPerson:
    def test_a_place_plate_is_not_one(self, make_subject: MakeSubject) -> None:
        found = asked(
            make_subject, "mara-ref", adding("characters", MARA), adding("assets", MARA_PLATE)
        )

        assert pictures_sent(found) == ["@ref:harbour-plate"]
        assert references_of(found) is None

    def test_a_prop_sheet_is_sent_to_the_take_and_is_not_one(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, SHOT_WITH_PROP, adding("assets", BOAT_SHEET))

        assert "@ref:boat-sheet" in pictures_sent(found)
        assert references_of(found) == [SHEET]

    def test_a_character_with_no_picture_has_no_references_key(
        self, make_subject: MakeSubject
    ) -> None:
        no_sheet = {"assets": lambda old: [old[0], *old[2:]]}

        assert references_of(asked(make_subject, "s03", no_sheet)) is None

    def test_the_first_frame_an_edit_starts_from_is_not_one_but_its_face_view_is(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "frame-2", ON_BOTH_FRAMES, with_views("three_quarter_right"))

        assert pictures_sent(found) == ["@ref:frame-1", RIGHT_VIEW]
        assert references_of(found) == [RIGHT_VIEW]

    def test_a_frame_is_none_even_when_it_names_the_person_it_shows(
        self, make_subject: MakeSubject
    ) -> None:
        named = {
            "assets": lambda old: [
                {**each, "subject_id": "fisherman"} if each["id"] == FRAME_ASSET["id"] else each
                for each in old
            ]
        }
        last = asked(make_subject, "frame-2", ON_BOTH_FRAMES, named)

        assert pictures_sent(last) == ["@ref:frame-1"]
        assert references_of(last) is None

    def test_a_frame_that_shows_two_people_is_one_for_neither(
        self, make_subject: MakeSubject
    ) -> None:
        last = asked(make_subject, "frame-2", BOTH_ON_FRAMES)

        assert pictures_sent(last) == ["@ref:frame-1"]
        assert [references_of(last, who) for who in (0, 1)] == [None, None]

    def test_the_frame_that_starts_from_their_sheets_names_each_sheet_for_its_person(
        self, make_subject: MakeSubject
    ) -> None:
        first = asked(make_subject, "frame-1", BOTH_ON_FRAMES)

        assert [references_of(first, who) for who in (0, 1)] == [[SHEET], ["@ref:mara-ref"]]


class TestATakeOnAFirstFrame:
    """It sends no plate, but the judge needs only pictures that show the person, so the take names
    those the frame was drawn from, one hop away, and never the frame.
    """

    def test_the_take_names_the_sheet_and_the_face_view_the_frame_was_drawn_from(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "s02", ON_FRAME, with_views("three_quarter_right"))

        assert "image_urls" not in found["input"]
        assert references_of(found) == [SHEET, RIGHT_VIEW]

    def test_the_frame_itself_is_not_named(self, make_subject: MakeSubject) -> None:
        found = asked(make_subject, "s02", ON_FRAME)

        assert "@ref:frame-1" not in (references_of(found) or [])

    def test_what_the_frame_was_drawn_from_stands_before_the_look_plate(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "s02", LOOKS, with_plate(TOWN), ON_FRAME, WEARS_TOWN)

        assert references_of(found) == [SHEET]

    def test_a_person_who_enters_and_is_not_in_the_frames_input_gets_their_own_sheet(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "s02", ON_FRAME, ENTERING)

        assert [person["name"] for person in found["shows"]["people"]] == ["The fisherman", "Mara"]
        assert [references_of(found, who) for who in (0, 1)] == [[SHEET], ["@ref:mara-ref"]]

    def test_the_person_who_enters_is_not_in_the_picture_the_frame_shows(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "frame-1", ON_FRAME, ENTERING)

        assert [person["name"] for person in found["shows"]["people"]] == ["The fisherman"]

    def test_a_frame_that_holds_no_picture_of_the_person_leaves_the_look_plate_to_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "s02", LOOKS, with_plate(TOWN), FRAME_OF_THE_PLACE, WEARS_TOWN)

        assert references_of(found) == ["@ref:fisherman-town-ref"]

    def test_a_look_without_a_plate_leaves_the_sheet_of_the_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        wearing = {"shots[1].looks": [DRY["id"]]}
        found = asked(make_subject, "s02", LOOKS, FRAME_OF_THE_PLACE, wearing)

        assert references_of(found) == [SHEET]

    def test_a_first_frame_the_user_keeps_leaves_the_sheet_and_the_view_to_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        kept = {
            "assets": lambda old: [
                {**each, "source": "user", "file": "frames/first.png", "depends_on": []}
                if each["id"] == FRAME_ASSET["id"]
                else each
                for each in old
            ]
        }
        found = asked(make_subject, "s02", ON_FRAME, kept, with_views("three_quarter_right"))

        assert references_of(found) == [SHEET, RIGHT_VIEW]

    @pytest.mark.parametrize("ruling", ["hidden", "out_of_frame"])
    def test_a_face_the_package_rules_out_keeps_its_references_for_the_judge_skips_it_by_face(
        self, make_subject: MakeSubject, ruling: str
    ) -> None:
        ruled_out = {"shots[1].staging.subjects[0].face": ruling}
        on_frame = asked(make_subject, "s02", ON_FRAME, ruled_out)
        taking = asked(make_subject, "s02", ruled_out)

        for found in (on_frame, taking):
            assert found["shows"]["people"][0]["face"] == ruling
            assert references_of(found) == [SHEET]


# The only picture of the fisherman is the library's front plate, so it is a face view and no sheet.
ONLY_A_FRONT_PLATE: Json = {"assets[1].view": "front"}
BACK_TO_THE_CAMERA: Json = {
    "shots[2].staging.subjects[0]": {
        "id": "fisherman",
        "screen": "center",
        "facing": "away",
        "turn": "back",
        "face": "hidden",
    }
}


class TestAHiddenFaceKeepsItsPlate:
    def test_the_plate_goes_with_a_shot_that_shows_the_back_of_the_head(
        self, make_subject: MakeSubject
    ) -> None:
        found = asked(make_subject, "s03", ONLY_A_FRONT_PLATE, BACK_TO_THE_CAMERA)

        assert references_of(found) == [SHEET]
        assert found["input"]["image_urls"].count(SHEET_MARKER) == 1

    def test_a_shot_that_shows_the_face_sends_the_plate_once(
        self, make_subject: MakeSubject
    ) -> None:
        to_the_lens = {"shots[2].staging.subjects[0].facing": "camera"}
        found = asked(make_subject, "s03", ONLY_A_FRONT_PLATE, to_the_lens)

        assert references_of(found) == [SHEET]
        assert found["input"]["image_urls"].count(SHEET_MARKER) == 1


class TestThePlanFitsItsContract:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(KEPT, id="a kept plate"),
            pytest.param(with_views("three_quarter_right"), id="a face view"),
            pytest.param(BOTH_ON_FRAMES, id="two people on frames"),
        ],
    )
    def test_the_references_are_what_the_schema_allows(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert plan_of(make_subject, edits).ok
