"""A character's identity master: the plan states it on every request of the person, sends it
first and draws the looks from it (the wording is UNTESTED against a generator).
"""

from __future__ import annotations

from export_docs import Json, MakeSubject, plan_of, request, requests
from identity_docs import (
    GARMENT,
    GENERATED_MASTER,
    MASTER_FILE,
    PHOTO_MASTER,
    town_from_master,
    with_assets,
)
from last_frame_docs import H3
from look_docs import LOOKS

PHOTO = f"@file:{MASTER_FILE}"
TOWN_PLATE = "fisherman-town-ref"


def sent(make_subject: MakeSubject, edits: Json, request_id: str) -> Json:
    return request(plan_of(make_subject, edits), request_id)


def identity_of(made: Json) -> str | None:
    (person,) = made["shows"]["people"]
    identity: str | None = person.get("identity")
    return identity


class TestTheMasterIsStated:
    def test_a_character_with_no_master_states_none(self, make_subject: MakeSubject) -> None:
        assert identity_of(sent(make_subject, {}, "fisherman-ref")) is None

    def test_the_plate_of_the_person_and_the_plate_of_a_look_state_the_photo(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **town_from_master()}

        plan = plan_of(make_subject, edits)

        assert identity_of(request(plan, "fisherman-ref")) == PHOTO
        assert identity_of(request(plan, TOWN_PLATE)) == PHOTO

    def test_a_take_states_the_master_whichever_pictures_it_sends(
        self, make_subject: MakeSubject
    ) -> None:
        assert identity_of(sent(make_subject, {**LOOKS, **town_from_master()}, "s02")) == PHOTO

    def test_a_master_that_is_drawn_is_stated_by_its_marker_and_waited_for(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**LOOKS, **town_from_master(GENERATED_MASTER)})
        plate, take = request(plan, TOWN_PLATE), request(plan, "s02")

        assert identity_of(plate) == identity_of(take) == "@ref:fisherman-master"
        assert "fisherman-master" in plate["depends_on"]
        assert "fisherman-master" in take["depends_on"]

    def test_a_master_drawn_is_made_before_the_plates_that_state_it(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, with_assets(GENERATED_MASTER))
        order = [each["id"] for each in requests(plan)]

        assert order.index("fisherman-master") < order.index("fisherman-ref")

    def test_the_master_does_not_state_itself(self, make_subject: MakeSubject) -> None:
        made = sent(make_subject, with_assets(GENERATED_MASTER), "fisherman-master")

        assert identity_of(made) is None


class TestTheMasterComesFirst:
    def test_a_take_sends_the_master_before_the_look_and_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, **LOOKS, **town_from_master(GENERATED_MASTER)}

        urls = sent(make_subject, edits, "s02")["input"]["reference_image_urls"]

        assert urls == ["@ref:fisherman-master", f"@ref:{TOWN_PLATE}", "@ref:harbour-plate"]

    def test_the_master_gives_the_face_and_the_look_plate_only_the_clothes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, **LOOKS, **town_from_master(GENERATED_MASTER)}

        prompt = sent(make_subject, edits, "s02")["input"]["prompt"]

        assert "Image 1: the fisherman's face, hair and build." in prompt
        assert "Image 2: the fisherman's clothes in this shot, not the face." in prompt

    def test_a_shot_with_no_look_sends_the_master_before_the_other_sheets(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3, **with_assets(GENERATED_MASTER)}

        urls = sent(make_subject, edits, "s02")["input"]["reference_image_urls"]

        assert urls[0] == "@ref:fisherman-master"
        assert "@ref:fisherman-ref" in urls

    def test_without_a_master_the_pictures_keep_their_old_roles(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = sent(make_subject, H3, "s02")["input"]["prompt"]

        assert "Image 1: the fisherman." in prompt


class TestALookIsDrawnFromTheMaster:
    def test_the_plate_names_the_master_for_the_face_and_the_garment_for_the_clothes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **town_from_master(PHOTO_MASTER, GARMENT)}

        made = sent(make_subject, edits, TOWN_PLATE)

        assert made["input"]["image_urls"] == [PHOTO, "@file:assets/suit.png"]
        assert (
            "Image 1 is the identity master of the fisherman, used only for the face, hair and "
            "build of the person. Image 2 is the garment of the fisherman, used only for the cut, "
            "colour and material of the clothes. Show the person from Image 1 wearing the clothes "
            "from Image 2" in made["input"]["prompt"]
        )

    def test_with_no_garment_the_brief_gives_the_clothes_and_the_master_is_not_copied(
        self, make_subject: MakeSubject
    ) -> None:
        made = sent(make_subject, {**LOOKS, **town_from_master()}, TOWN_PLATE)

        assert "Show the person from Image 1 dressed" in made["input"]["prompt"]
        assert "their clothing from Image 1 is not used" in made["input"]["prompt"]
