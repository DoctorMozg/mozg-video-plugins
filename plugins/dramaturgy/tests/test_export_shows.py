"""What a request says its picture shows: the people with their heights and outfits, the props
with their sizes, the place, the palette and the medium, for the judges of the generation plan.
"""

from __future__ import annotations

import pytest
from export_docs import BUILD, LIP_SYNC, Json, MakeSubject, adding, plan_of, request, requests
from face_view_docs import combined
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET
from lipsync_docs import FISHERMAN_SPEAKS, lines_added, spoken
from look_docs import LOOKS, TOWN, look_plate, with_plate

FISHERMAN = {
    "name": "The fisherman",
    "height_cm": 178,
    "wears": "yellow oilskin coat, dark trousers, rubber boots",
}
# The fisherman where the request sends his sheet, named by the request that draws it.
FISHERMAN_SHEET = {**FISHERMAN, "references": ["@ref:fisherman-ref"]}
# Staged turned to the camera, so the take tells the judge his eyes stay off the lens.
FISHERMAN_TURNED = {**FISHERMAN, "eyes": "off_lens", "references": ["@ref:fisherman-ref"]}
BOAT = {"name": "Small blue boat", "size_cm": 360, "size_axis": "length"}
HARBOUR = {
    "name": "Fishing harbour",
    "spec": (
        "small stone harbour with a wooden pier, moored fishing boats and a narrow harbour mouth"
    ),
    "time_of_day": "dawn",
    "lighting": "low sun through thin mist, cool shadows, warm highlights",
}
BOAT_SHEET: Json = {
    "id": "boat-sheet",
    "kind": "prop sheet",
    "subject_id": "boat",
    "brief": "The small blue boat, side view.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}
FACE = "shots[1].staging.subjects[0].face"
MONOCHROME: Json = {"brief.palette": "monochrome"}
PAINTERLY: Json = {"brief.style_family": "painterly"}
# The base package's style line names a photographed look and writes no style family.
TAKEN_FROM_THE_LINE = {"medium": {"family": "live_action"}}
SUN = {"source": "low sun", "side": "left"}
LAMP = {"source": "paraffin lamp", "side": "above"}
LIT: Json = {"locations[0].light": [SUN, LAMP]}
FRAMES: Json = {
    "assets": lambda old: [*old, {**FRAME_ASSET}, {**LAST_FRAME_ASSET}],
    "shots[1].first_frame": "frame-1",
    "shots[1].last_frame": "frame-2",
}


def shows(make_subject: MakeSubject, request_id: str, edits: Json | None = None) -> Json:
    found = request(plan_of(make_subject, edits), request_id)["shows"]
    assert isinstance(found, dict)
    return found


def without_motion(found: Json) -> Json:
    """What a take shows of its picture; what it does is the business of test_export_motion."""
    return {key: value for key, value in found.items() if key != "motion"}


def unpictured(found: Json) -> Json:
    """What a request shows without the pictures of its input, which differ from frame to take."""
    people = [{k: v for k, v in each.items() if k != "references"} for each in found["people"]]
    return {**found, "people": people}


class TestThePlates:
    def test_a_character_plate_shows_that_person_and_nothing_else(
        self, make_subject: MakeSubject
    ) -> None:
        assert shows(make_subject, "fisherman-ref") == {
            "people": [FISHERMAN],
            **TAKEN_FROM_THE_LINE,
        }

    def test_a_place_plate_shows_the_place_with_nobody_and_nothing_in_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert shows(make_subject, "harbour-plate") == {
            "people": [],
            "props": [],
            "place": HARBOUR,
            **TAKEN_FROM_THE_LINE,
        }

    def test_a_prop_plate_shows_the_prop_with_nobody_and_no_place(
        self, make_subject: MakeSubject
    ) -> None:
        assert shows(make_subject, "boat-sheet", adding("assets", BOAT_SHEET)) == {
            "people": [],
            "props": [BOAT],
            **TAKEN_FROM_THE_LINE,
        }

    def test_a_look_plate_shows_its_wearer_in_the_outfit_of_the_look(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(LOOKS, with_plate(TOWN))

        assert shows(make_subject, look_plate(TOWN)["id"], edits) == {
            "people": [{**FISHERMAN_SHEET, "wears": "dark wool suit"}],
            **TAKEN_FROM_THE_LINE,
        }


class TestTheBuildOfAPerson:
    def test_the_build_of_the_identity_anchors_is_shown_with_the_person(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"characters[0].identity_anchors.build": BUILD}

        [person] = shows(make_subject, "s03", edits)["people"]

        assert person["build"] == BUILD

    def test_a_character_with_no_build_has_no_key(self, make_subject: MakeSubject) -> None:
        [person] = shows(make_subject, "s03")["people"]

        assert "build" not in person

    def test_a_blank_build_is_left_out(self, make_subject: MakeSubject) -> None:
        edits = {"characters[0].identity_anchors.build": "  "}

        [person] = shows(make_subject, "s03", edits)["people"]

        assert "build" not in person


class TestTheTakesAndFrames:
    def test_a_take_shows_the_people_props_and_place_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        assert without_motion(shows(make_subject, "s03")) == {
            "people": [FISHERMAN_TURNED],
            "props": [BOAT],
            "place": HARBOUR,
            **TAKEN_FROM_THE_LINE,
        }

    def test_a_take_of_an_empty_shot_says_that_nobody_is_in_the_picture(
        self, make_subject: MakeSubject
    ) -> None:
        assert without_motion(shows(make_subject, "s01")) == {
            "people": [],
            "props": [],
            "place": HARBOUR,
            **TAKEN_FROM_THE_LINE,
        }

    def test_the_frames_of_a_shot_show_what_its_take_does(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, FRAMES)

        assert (
            unpictured(request(plan, "frame-1")["shows"])
            == unpictured(request(plan, "frame-2")["shows"])
            == unpictured(without_motion(request(plan, "s02")["shows"]))
        )

    def test_a_frame_that_no_shot_names_shows_only_the_medium_of_the_film(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"assets": lambda old: [*old, {**FRAME_ASSET}]}

        assert request(plan_of(make_subject, edits), "frame-1")["shows"] == TAKEN_FROM_THE_LINE

    def test_the_outfit_is_that_of_the_look_in_force_in_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(LOOKS, {"shots[1].looks": [TOWN["id"]]})

        [person] = shows(make_subject, "s02", edits)["people"]

        assert person["wears"] == "dark wool suit"

    def test_a_person_in_the_staging_order_is_listed_in_that_order(
        self, make_subject: MakeSubject
    ) -> None:
        mara = {"id": "mara", "name": "Mara"}
        edits = {
            **adding("characters", mara),
            "shots[1].characters": ["fisherman", "mara"],
            "shots[1].staging.subjects": lambda old: [
                {"id": "mara", "screen": "right", "facing": "left"},
                *old,
            ],
        }

        names = [person["name"] for person in shows(make_subject, "s02", edits)["people"]]

        assert names == ["Mara", "The fisherman"]


# Mara is listed in the second shot and the staging places only the fisherman; both frames exist.
MARA_LISTED: Json = {
    **adding("characters", {"id": "mara", "name": "Mara", "height_cm": 165}),
    **FRAMES,
    "shots[1].characters": ["fisherman", "mara"],
}


class TestWhoWalksIntoATake:
    """A frame is one moment and shows who the staging places; a take also shows whoever the shot
    lists and the staging leaves out, so the judge does not call a cast member who enters extra.
    """

    def names(self, make_subject: MakeSubject, request_id: str) -> list[object]:
        people = shows(make_subject, request_id, MARA_LISTED)["people"]
        return [each["name"] for each in people]

    def test_the_take_lists_the_placed_and_then_the_one_who_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        assert self.names(make_subject, "s02") == ["The fisherman", "Mara"]

    def test_the_frames_of_the_take_list_only_the_placed(self, make_subject: MakeSubject) -> None:
        assert self.names(make_subject, "frame-1") == ["The fisherman"]
        assert self.names(make_subject, "frame-2") == ["The fisherman"]

    def test_the_one_left_out_is_stated_with_a_height_and_no_ruling_of_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        *_, entering = shows(make_subject, "s02", MARA_LISTED)["people"]

        assert entering == {"name": "Mara", "height_cm": 165}


class TestWhatThePackageLeavesOut:
    def test_a_person_with_no_height_has_none_stated(self, make_subject: MakeSubject) -> None:
        [person] = shows(make_subject, "s02", {"characters[0].height_cm": None})["people"]

        assert person == {k: v for k, v in FISHERMAN_TURNED.items() if k != "height_cm"}

    def test_a_prop_with_no_size_is_listed_by_name_alone(self, make_subject: MakeSubject) -> None:
        edits = {"props[0].size_cm": None, "props[0].size_axis": None}

        assert shows(make_subject, "s04", edits)["props"] == [{"name": "Small blue boat"}]

    def test_a_place_keeps_only_the_words_the_package_gives(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"locations[0].lighting": None, "locations[0].time_of_day": None}

        [place] = [shows(make_subject, "s01", edits)["place"]]

        assert place == {"name": HARBOUR["name"], "spec": HARBOUR["spec"]}

    def test_a_scene_with_no_place_shows_none(self, make_subject: MakeSubject) -> None:
        assert "place" not in shows(make_subject, "s01", {"scenes[0].location_id": None})


class TestAFaceThePackageRulesOut:
    @pytest.mark.parametrize("ruling", ["out_of_frame", "hidden"])
    def test_the_person_is_listed_with_the_ruling(
        self, make_subject: MakeSubject, ruling: str
    ) -> None:
        [person] = shows(make_subject, "s02", {FACE: ruling})["people"]

        assert person["face"] == ruling

    def test_a_face_that_is_seen_has_no_such_key(self, make_subject: MakeSubject) -> None:
        [person] = shows(make_subject, "s02")["people"]

        assert "face" not in person


class TestAPersonSeenInGlass:
    GLASS = "the harbour office window"
    SEEN = "shots[1].staging.subjects[0].seen_in"

    def test_the_person_names_the_glass_they_are_meant_to_be_seen_in(
        self, make_subject: MakeSubject
    ) -> None:
        [person] = shows(make_subject, "s02", {self.SEEN: self.GLASS})["people"]

        assert person["seen_in"] == self.GLASS

    def test_a_person_staged_with_no_glass_has_no_such_key(self, make_subject: MakeSubject) -> None:
        [person] = shows(make_subject, "s02")["people"]

        assert "seen_in" not in person

    def test_a_cast_member_the_staging_leaves_out_is_not_seen_in_any_glass(
        self, make_subject: MakeSubject
    ) -> None:
        *_, entering = shows(make_subject, "s02", {**MARA_LISTED, self.SEEN: self.GLASS})["people"]

        assert "seen_in" not in entering


# The fisherman's voice: the request of the first line they speak, which LIP_SYNC moves to s02.
VOICE = "@ref:narration_s01"


def person(make_subject: MakeSubject, request_id: str, edits: Json) -> Json:
    """The one person a request of the harbour example shows."""
    (found,) = shows(make_subject, request_id, edits)["people"]
    assert isinstance(found, dict)
    return found


class TestWhoIsHeard:
    def test_the_speaker_of_a_lip_sync_take_speaks_with_their_voice(
        self, make_subject: MakeSubject
    ) -> None:
        heard = person(make_subject, "s02", LIP_SYNC)

        assert (heard.get("speaks"), heard.get("voice")) == (True, VOICE)

    def test_a_person_with_a_line_elsewhere_keeps_their_voice_and_says_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, LIP_SYNC)
        (heard,) = request(plan, "s03")["shows"]["people"]

        assert ("speaks" in heard, heard.get("voice")) == (False, VOICE)
        assert request(plan, "s03")["depends_on"][-1] == "narration_s01"

    def test_a_voice_over_line_gives_a_voice_and_no_speech_on_screen(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**FISHERMAN_SPEAKS, **lines_added(spoken("s02", delivery="voice_over"))}

        heard = person(make_subject, "s02", edits)

        assert ("speaks" in heard, heard.get("voice")) == (False, "@ref:line_fisherman")

    def test_the_voice_is_the_first_line_of_the_package(self, make_subject: MakeSubject) -> None:
        edits = {**LIP_SYNC, **lines_added(spoken("s03", delivery="voice_over"))}

        assert person(make_subject, "s03", edits)["voice"] == VOICE

    def test_a_character_with_no_line_has_no_voice(self, make_subject: MakeSubject) -> None:
        heard = person(make_subject, "s02", {})

        assert {"speaks", "voice"} & set(heard) == set()

    def test_a_plate_is_never_heard(self, make_subject: MakeSubject) -> None:
        assert shows(make_subject, "fisherman-ref", LIP_SYNC) == {
            "people": [FISHERMAN],
            **TAKEN_FROM_THE_LINE,
        }


class TestWhichRequestsSayIt:
    def test_an_image_and_a_video_request_do_and_a_speech_and_a_music_request_do_not(
        self, make_subject: MakeSubject
    ) -> None:
        found = requests(plan_of(make_subject))

        assert {(each["kind"], "shows" in each) for each in found} == {
            ("image", True),
            ("video", True),
            ("speech", False),
            ("music", False),
        }

    def test_the_plan_with_them_fits_its_contract(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, combined(FRAMES, {FACE: "hidden"}))

        assert export.ok


class TestThePaletteOfTheFilm:
    def test_a_film_in_colour_leaves_the_palette_out(self, make_subject: MakeSubject) -> None:
        found = requests(plan_of(make_subject, FRAMES))

        assert [each["id"] for each in found if "palette" in each.get("shows", {})] == []

    def test_a_monochrome_film_says_so_in_every_picture_and_take_and_nowhere_else(
        self, make_subject: MakeSubject
    ) -> None:
        found = requests(plan_of(make_subject, combined(FRAMES, MONOCHROME)))

        assert {(each["kind"], each.get("shows", {}).get("palette")) for each in found} == {
            ("image", "monochrome"),
            ("video", "monochrome"),
            ("speech", None),
            ("music", None),
        }

    def test_the_palette_comes_after_what_the_take_shows_and_does(
        self, make_subject: MakeSubject
    ) -> None:
        assert list(shows(make_subject, "s02", MONOCHROME)) == [
            "people",
            "props",
            "place",
            "motion",
            "palette",
            "medium",
        ]

    def test_the_monochrome_plan_fits_its_contract(self, make_subject: MakeSubject) -> None:
        assert plan_of(make_subject, combined(FRAMES, MONOCHROME)).ok


class TestTheMediumOfTheFilm:
    def test_a_brief_that_names_no_style_family_states_no_medium(
        self, make_subject: MakeSubject
    ) -> None:
        found = requests(plan_of(make_subject, combined(FRAMES, {"brief.style_line": None})))

        assert [each["id"] for each in found if "medium" in each.get("shows", {})] == []

    def test_the_family_is_copied_to_every_picture_and_take_and_nowhere_else(
        self, make_subject: MakeSubject
    ) -> None:
        found = requests(plan_of(make_subject, combined(FRAMES, PAINTERLY)))

        media = {
            (each["kind"], each.get("shows", {}).get("medium", {}).get("family")) for each in found
        }
        assert media == {
            ("image", "painterly"),
            ("video", "painterly"),
            ("speech", None),
            ("music", None),
        }

    def test_the_medium_comes_after_the_palette(self, make_subject: MakeSubject) -> None:
        assert list(shows(make_subject, "s02", combined(MONOCHROME, PAINTERLY)))[-2:] == [
            "palette",
            "medium",
        ]

    @pytest.mark.parametrize(
        "family",
        ["live_action", "animation_2d", "animation_3d", "stop_motion", "painterly", "mixed"],
    )
    def test_each_family_fits_the_contract(self, make_subject: MakeSubject, family: str) -> None:
        export = plan_of(make_subject, combined(FRAMES, {"brief.style_family": family}))

        assert export.ok
        assert shows(make_subject, "s02", {"brief.style_family": family})["medium"] == {
            "family": family
        }


class TestTheMediumTheStyleLineNames:
    """A brief written before `style_family` still names its medium in the style line; without the
    medium the judge never asks whether a take looks like another medium (an overlay in a
    photographed film was passed unasked).
    """

    def test_a_line_that_names_one_medium_gives_the_medium(self, make_subject: MakeSubject) -> None:
        edits: Json = {"brief.style_line": "Near-monochrome night photography, hard top light."}

        assert shows(make_subject, "s02", edits)["medium"] == {"family": "live_action"}

    def test_the_plan_says_it_took_the_medium_from_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {"brief.style_line": "Watercolour washes on rough paper."}

        notes = plan_of(make_subject, edits).notes

        assert [
            (each.path, "painterly" in each.text) for each in notes if "medium" in each.text
        ] == [("brief.style_family", True)]

    def test_a_line_that_names_two_mediums_gives_none(self, make_subject: MakeSubject) -> None:
        edits: Json = {"brief.style_line": "Photographed like a calm documentary, painted skies."}

        assert "medium" not in shows(make_subject, "s02", edits)

    def test_a_line_that_names_no_medium_gives_none(self, make_subject: MakeSubject) -> None:
        edits: Json = {"brief.style_line": "Soft dawn light, warm highlights."}

        assert "medium" not in shows(make_subject, "s02", edits)

    def test_the_written_family_wins_over_the_line(self, make_subject: MakeSubject) -> None:
        edits: Json = {
            "brief.style_line": "Near-monochrome night photography.",
            "brief.style_family": "animation_3d",
        }

        assert shows(make_subject, "s02", edits)["medium"] == {"family": "animation_3d"}


class TestTheLightOfThePlace:
    def test_a_take_on_side_a_states_the_light_as_the_package_writes_it(
        self, make_subject: MakeSubject
    ) -> None:
        assert shows(make_subject, "s02", LIT)["light"] == [SUN, LAMP]

    @pytest.mark.parametrize(
        ("written", "seen"),
        [
            ("left", "right"),
            ("right", "left"),
            ("front", "back"),
            ("back", "front"),
            ("above", "above"),
        ],
    )
    def test_a_take_on_side_b_sees_the_light_turned_round(
        self, make_subject: MakeSubject, written: str, seen: str
    ) -> None:
        edits = {"locations[0].light": [{"source": "low sun", "side": written}]}

        assert shows(make_subject, "s04", edits)["light"] == [{"source": "low sun", "side": seen}]

    def test_a_shot_with_no_staging_sees_it_from_side_a(self, make_subject: MakeSubject) -> None:
        edits = {**LIT, "shots[3].staging": None}

        assert shows(make_subject, "s04", edits)["light"] == [SUN, LAMP]

    def test_the_frames_of_a_shot_state_the_light_of_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(FRAMES, LIT)

        assert shows(make_subject, "frame-1", edits)["light"] == [SUN, LAMP]
        assert shows(make_subject, "frame-2", edits)["light"] == [SUN, LAMP]

    def test_a_place_plate_is_lit_evenly_and_states_no_light(
        self, make_subject: MakeSubject
    ) -> None:
        assert "light" not in shows(make_subject, "harbour-plate", LIT)

    def test_a_place_that_names_no_light_states_none(self, make_subject: MakeSubject) -> None:
        assert "light" not in shows(make_subject, "s02")

    def test_the_light_follows_the_place(self, make_subject: MakeSubject) -> None:
        assert list(shows(make_subject, "s02", LIT))[:5] == [
            "people",
            "props",
            "place",
            "light",
            "motion",
        ]

    def test_the_lit_plan_fits_its_contract(self, make_subject: MakeSubject) -> None:
        assert plan_of(make_subject, combined(FRAMES, LIT)).ok
