"""The look line: a prompt on a first frame names each person of the picture again, shortly, so
that a person who comes into view has a face to be drawn from.
"""

from __future__ import annotations

import pytest
from dramakit.export_anchors import HIDDEN_FACE, look_sentences
from dramakit.package import Character, IdentityAnchors, Look
from dramakit.package_terms import Face
from export_docs import MARA, Json, MakeSubject, adding, plan_of, request
from face_view_docs import combined
from frame_docs import ON_FRAME
from last_frame_docs import H3
from look_docs import LOOKS, TOWN

FISHERMAN_LINE = "The fisherman: male, short grey hair under a dark wool cap, calm and weathered."
MARA_LINE = "Mara: female, black hair in a braid, alert."
FISHERMAN_IN_SHADOW = f"The fisherman: male, short grey hair under a dark wool cap, {HIDDEN_FACE}."
FACE = "shots[1].staging.subjects[0].face"
MARA_STAGED: Json = {"id": "mara", "screen": "right", "facing": "left"}
# Mara stands beside the fisherman in the second shot, who is placed first.
BOTH_STAGED: Json = {
    **adding("characters", MARA),
    "shots[1].characters": ["fisherman", "mara"],
    "shots[1].staging.subjects": lambda old: [*old, {**MARA_STAGED}],
}
# Mara is listed in the shot and the staging leaves her out of the frame.
TOM: Json = {
    "id": "tom",
    "name": "Tom",
    "identity_anchors": {"sex": "male", "hair": "red hair", "base_expression": "grinning"},
}
NO_ANCHORS: Json = {"id": "tom", "name": "Tom"}
TOM_LINE = "Tom: male, red hair, grinning."
# The shot lists Tom ahead of Mara, and the staging places neither.
TWO_UNPLACED: Json = {
    **adding("characters", MARA, TOM),
    "shots[1].characters": ["fisherman", "tom", "mara"],
}
MARA_UNPLACED: Json = {**adding("characters", MARA), "shots[1].characters": ["fisherman", "mara"]}
NOBODY: Json = {"shots[1].characters": [], "shots[1].staging.subjects": []}
TOWN_IN_S02: Json = {**LOOKS, "shots[1].looks": [TOWN["id"]]}
ANCHORS = IdentityAnchors(
    sex="female",
    age_range="mid 30s",
    hair="braided black hair",
    outfit="green parka",
    base_expression="winged green eyeliner and a level stare",
    build="tall",
)


def person(anchors: IdentityAnchors | None = ANCHORS) -> Character:
    return Character(id="ines", name="Ines", identity_anchors=anchors)


def prompt_of(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> str:
    return str(request(plan_of(make_subject, edits), shot)["input"]["prompt"])


def opening_of(prompt: str) -> str:
    """What the prompt says before the starting state."""
    return prompt.split("Starting state:")[0].strip()


class TestTheLookSentence:
    def test_it_names_the_sex_the_hair_and_the_face_of_the_anchors(self) -> None:
        assert look_sentences(person(), None, None) == [
            "Ines: female, braided black hair, winged green eyeliner and a level stare."
        ]

    @pytest.mark.parametrize("left_out", ["mid 30s", "green parka", "tall"])
    def test_the_age_the_outfit_and_the_build_are_left_to_the_picture(self, left_out: str) -> None:
        assert left_out not in look_sentences(person(), None, None)[0]

    def test_a_typical_line_stays_near_fifteen_words(self) -> None:
        (line,) = look_sentences(person(), None, None)

        assert len(line.split()) <= 16

    def test_the_hair_of_a_look_replaces_the_hair_of_the_anchors(self) -> None:
        look = Look(id="ines-town", hair="a cropped fade", outfit="dark suit")

        (line,) = look_sentences(person(), look, None)

        assert "cropped fade" in line
        assert "braided" not in line
        assert "dark suit" not in line

    def test_a_look_that_sets_no_hair_leaves_the_hair_of_the_anchors(self) -> None:
        (line,) = look_sentences(person(), Look(id="ines-coat", outfit="dark suit"), None)

        assert "braided black hair" in line

    def test_a_face_that_is_seen_keeps_its_expression(self) -> None:
        (line,) = look_sentences(person(), None, None)

        assert "winged green eyeliner" in line

    def test_a_face_out_of_frame_is_not_described(self) -> None:
        assert look_sentences(person(), None, Face.OUT_OF_FRAME) == ["Ines: female."]

    def test_a_hidden_face_is_told_as_shadow_and_not_by_the_expression_of_the_anchors(
        self,
    ) -> None:
        assert look_sentences(person(), None, Face.HIDDEN) == [
            f"Ines: female, braided black hair, {HIDDEN_FACE}."
        ]

    def test_a_hidden_face_needs_no_anchors_to_be_told(self) -> None:
        assert look_sentences(person(None), None, Face.HIDDEN) == [f"Ines: {HIDDEN_FACE}."]

    @pytest.mark.parametrize(
        "anchors",
        [
            pytest.param(None, id="no anchors"),
            pytest.param(IdentityAnchors(), id="empty anchors"),
            pytest.param(IdentityAnchors(outfit="green parka", build="tall"), id="no face words"),
            pytest.param(IdentityAnchors(hair="  ", base_expression=" "), id="blank words"),
        ],
    )
    def test_a_person_with_nothing_to_say_gets_no_line(
        self, anchors: IdentityAnchors | None
    ) -> None:
        assert look_sentences(person(anchors), None, None) == []


class TestTheLineInThePromptOnAFrame:
    def test_it_comes_first_ahead_of_the_starting_state(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, ON_FRAME)

        assert prompt.startswith(f"{FISHERMAN_LINE} Starting state:")

    def test_two_people_stand_in_the_order_of_the_staging(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, BOTH_STAGED))

        assert opening_of(prompt) == f"{FISHERMAN_LINE} {MARA_LINE}"

    def test_a_person_the_shot_lists_and_the_staging_leaves_out_comes_after_the_placed(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, MARA_UNPLACED))

        assert opening_of(prompt) == f"{FISHERMAN_LINE} {MARA_LINE}"

    def test_those_left_out_follow_in_the_order_the_shot_lists_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ON_FRAME, TWO_UNPLACED)

        prompt = prompt_of(make_subject, edits)

        assert opening_of(prompt) == f"{FISHERMAN_LINE} {TOM_LINE} {MARA_LINE}"

    def test_the_frame_the_take_opens_on_is_told_only_the_people_it_shows(
        self, make_subject: MakeSubject
    ) -> None:
        frame = prompt_of(make_subject, combined(ON_FRAME, MARA_UNPLACED), "frame-1")

        assert "Mara" not in frame
        assert "The fisherman: male, late 50s" in frame

    def test_a_person_left_out_who_has_no_anchors_gets_no_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            ON_FRAME,
            {**adding("characters", NO_ANCHORS), "shots[1].characters": ["fisherman", "tom"]},
        )

        assert opening_of(prompt_of(make_subject, edits)) == FISHERMAN_LINE

    def test_a_shot_with_nobody_in_the_frame_gets_none(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, NOBODY))

        assert prompt.startswith("Starting state:")

    def test_a_shot_with_no_staging_names_the_characters_it_lists(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, {"shots[1].staging": None}))

        assert opening_of(prompt) == FISHERMAN_LINE

    def test_a_hidden_face_is_told_as_shadow(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, {FACE: "hidden"}))

        assert (
            opening_of(prompt)
            == f"The fisherman: male, short grey hair under a dark wool cap, {HIDDEN_FACE}."
        )
        assert "weathered" not in prompt

    def test_a_face_out_of_frame_is_left_out_of_the_look_line(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, {FACE: "out_of_frame"}))

        assert opening_of(prompt) == "The fisherman: male."
        assert "weathered" not in prompt

    def test_two_people_where_one_face_is_hidden(self, make_subject: MakeSubject) -> None:
        edits = combined(ON_FRAME, BOTH_STAGED, {FACE.replace("[0]", "[1]"): "hidden"})

        prompt = prompt_of(make_subject, edits)

        assert opening_of(prompt) == (
            f"{FISHERMAN_LINE} Mara: female, black hair in a braid, {HIDDEN_FACE}."
        )

    def test_the_hair_of_the_look_in_force_stands_in_place_of_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, TOWN_IN_S02))

        assert opening_of(prompt) == "The fisherman: male, combed back, no cap, calm and weathered."

    def test_the_outfit_of_the_look_is_not_said(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, TOWN_IN_S02))

        assert "wool suit" not in opening_of(prompt)

    def test_h3_max_is_told_the_same_line(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, H3))

        assert f"cinematic. {FISHERMAN_LINE}" in prompt

    def test_the_full_prompt_of_a_shot_on_no_frame_names_the_person_once_and_in_full(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {})

        assert FISHERMAN_LINE not in prompt
        assert prompt.count("The fisherman: male, late 50s") == 1

    def test_the_take_names_the_look_line_among_the_parts_that_said_something(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, ON_FRAME), "s02")

        assert sent["context"]["prompt_parts"][0] == "cast"
        assert sent["context"]["on_frame"] is True
