"""The size sentence in the prompts: a prop plate states its own size, a frame and a take state
the size of each prop of their shot beside the person it is measured by.
"""

from __future__ import annotations

import pytest
from dramakit.export_wording import PLAIN_GROUND, PLAIN_SURFACES
from export_docs import EVEN_LIGHT, Json, MakeSubject, adding, plan_of, request
from face_view_docs import combined
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET

BOAT = "The small blue boat is about 360 cm long"
BOAT_AGAINST_THE_MAN = f"{BOAT}, about 2 times the fisherman's height."
BOAT_SHEET: Json = {
    "id": "boat-sheet",
    "kind": "prop sheet",
    "subject_id": "boat",
    "brief": "The small blue boat, side view.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}
# Shot s03 of the harbour package shows the fisherman and the boat.
FRAME_OF_S03: Json = {
    "assets": lambda old: [*old, {**FRAME_ASSET}, {**LAST_FRAME_ASSET}],
    "shots[2].first_frame": "frame-1",
    "shots[2].last_frame": "frame-2",
}
# Shot s02 does not continue from the shot before it, so it can open on a frame; the boat joins it.
S02_ON_A_FRAME: Json = {
    "assets": lambda old: [*old, {**FRAME_ASSET}],
    "shots[1].first_frame": "frame-1",
    "shots[1].props": ["boat"],
}
OAR: Json = {
    **adding("props", {"id": "oar", "name": "Oar", "size_cm": 200, "size_axis": "length"}),
    "shots[2].props": ["boat", "oar"],
}


def prompt(make_subject: MakeSubject, edits: Json, request_id: str) -> str:
    sent = request(plan_of(make_subject, edits), request_id)["input"]["prompt"]
    assert isinstance(sent, str)
    return sent


# The fisherman has no height, and Mara, listed in the shot and not placed, is 160 cm.
MARA_ENTERS: Json = {
    **adding("characters", {"id": "mara", "name": "Mara", "height_cm": 160}),
    "characters[0].height_cm": None,
    "shots[2].characters": ["fisherman", "mara"],
}


class TestWhoTheSizeIsMeasuredBy:
    def test_a_take_measures_by_the_first_with_a_height_among_those_who_may_enter(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, MARA_ENTERS, "s03")

        assert f"{BOAT}, about 2 times Mara's height." in sent

    def test_a_frame_of_the_take_measures_by_those_it_shows_and_has_none_to_measure_by(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, combined(MARA_ENTERS, FRAME_OF_S03), "frame-1")

        assert f"{BOAT}." in sent
        assert "Mara's height" not in sent


class TestThePlateOfAProp:
    def test_it_states_the_size_of_the_prop_after_the_brief_and_nothing_beside_it(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, adding("assets", BOAT_SHEET), "boat-sheet")

        assert sent == (
            "Image 1 is the location plate of Fishing harbour, used only for the layout, "
            "materials, colours and light of the place. "
            f"Keep these as the pictures show them. {PLAIN_SURFACES} "
            f"The small blue boat, side view. {BOAT}. "
            "Soft dawn light and low mist, muted blues with one yellow accent, "
            f"photographed like a calm documentary. {PLAIN_GROUND} {EVEN_LIGHT}"
        )

    def test_a_prop_with_no_size_is_stated_none(self, make_subject: MakeSubject) -> None:
        edits = combined(
            adding("assets", BOAT_SHEET), {"props[0].size_cm": None, "props[0].size_axis": None}
        )

        assert " cm " not in prompt(make_subject, edits, "boat-sheet")

    @pytest.mark.parametrize("plate", ["harbour-plate", "fisherman-ref"])
    def test_a_plate_of_a_place_or_a_person_states_no_size(
        self, make_subject: MakeSubject, plate: str
    ) -> None:
        assert " cm " not in prompt(make_subject, {}, plate)


class TestTheFramesOfAShot:
    def test_a_first_frame_states_the_size_of_the_prop_against_the_person_beside_it(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, FRAME_OF_S03, "frame-1")

        assert BOAT_AGAINST_THE_MAN in sent

    def test_the_sentence_follows_the_brief_and_leads_the_framing_and_the_identity(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(FRAME_OF_S03, {"shots[2].camera.size": "medium"})

        sent = prompt(make_subject, edits, "frame-1")

        places = [
            sent.index(text)
            for text in (
                "dawn light on the water.",
                BOAT_AGAINST_THE_MAN,
                "Frame the picture",
                "The fisherman: male",
            )
        ]
        assert places == sorted(places)

    def test_a_last_frame_that_edits_the_first_states_the_size_too(
        self, make_subject: MakeSubject
    ) -> None:
        assert BOAT_AGAINST_THE_MAN in prompt(make_subject, FRAME_OF_S03, "frame-2")

    def test_a_frame_of_a_shot_with_no_prop_states_no_size(self, make_subject: MakeSubject) -> None:
        edits = {
            "assets": lambda old: [*old, {**FRAME_ASSET}],
            "shots[1].first_frame": "frame-1",
        }

        assert " cm " not in prompt(make_subject, edits, "frame-1")


class TestTheBodyAFrameMeasuresBy:
    def test_a_person_with_no_height_leaves_the_prop_with_its_own_size(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(FRAME_OF_S03, {"characters[0].height_cm": None})

        assert f"{BOAT}." in prompt(make_subject, edits, "frame-1")
        assert "fisherman's height" not in prompt(make_subject, edits, "frame-1")

    def test_a_person_the_staging_leaves_out_of_the_frame_is_no_body_to_measure_by(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(FRAME_OF_S03, {"shots[2].staging.subjects": lambda old: [old[1]]})

        sent = prompt(make_subject, edits, "frame-1")

        assert f"{BOAT}." in sent
        assert "fisherman's height" not in sent

    def test_a_shot_with_no_staging_is_measured_by_the_first_of_its_characters(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(FRAME_OF_S03, {"shots[2].staging": None})

        assert BOAT_AGAINST_THE_MAN in prompt(make_subject, edits, "frame-1")


class TestTheTakeOfAShot:
    def test_it_states_the_size_after_the_props_and_before_the_staging(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, {}, "s03")

        places = [
            sent.index(text)
            for text in (
                "Small blue boat: weathered clinker-built dinghy",
                BOAT_AGAINST_THE_MAN,
                "The fisherman is on the left of the frame",
            )
        ]
        assert places == sorted(places)

    def test_a_take_on_a_first_frame_leaves_it_to_the_frame(
        self, make_subject: MakeSubject
    ) -> None:
        assert BOAT_AGAINST_THE_MAN in prompt(make_subject, S02_ON_A_FRAME, "frame-1")
        assert " cm " not in prompt(make_subject, S02_ON_A_FRAME, "s02")

    def test_a_shot_with_no_character_states_the_size_alone(
        self, make_subject: MakeSubject
    ) -> None:
        assert f"{BOAT}." in prompt(make_subject, {}, "s04")

    def test_a_shot_with_no_sized_prop_states_none(self, make_subject: MakeSubject) -> None:
        assert " cm " not in prompt(make_subject, {}, "s02")


class TestPropsBesideEachOther:
    def test_a_take_compares_each_prop_with_the_one_after_it(
        self, make_subject: MakeSubject
    ) -> None:
        sent = prompt(make_subject, OAR, "s03")

        assert (
            "The small blue boat is about 360 cm long, about 2 times the fisherman's height "
            "and larger than the oar. "
            "The oar is about 200 cm long, longer than the fisherman is tall."
        ) in sent

    def test_a_prop_with_no_size_is_left_out_of_the_comparison(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(OAR, {"props[1].size_cm": None, "props[1].size_axis": None})

        sent = prompt(make_subject, edits, "s03")

        assert BOAT_AGAINST_THE_MAN in sent
        assert "oar is about" not in sent
        assert "larger than the oar" not in sent
