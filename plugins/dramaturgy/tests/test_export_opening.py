"""The shot a first frame opens, as the frame needs it: its size, its people and the light."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.export_opening import Opening, Person, opening_of
from dramakit.package import Package, Shot
from export_docs import MARA, adding
from face_view_docs import turned
from look_docs import LOOKS, TOWN

MakePackage = Callable[..., Package]

FISHERMAN_ANCHORS = "male, late 50s, short grey hair under a dark wool cap, yellow oilskin coat"


def opened(make_package: MakePackage, edits: dict[str, object] | None = None) -> Opening:
    package = make_package(edits)
    return opening_of(package, shot_of(package))


def shot_of(package: Package, shot_id: str = "s02") -> Shot:
    shot = package.shot(shot_id)
    assert shot is not None
    return shot


class TestTheSizeAndThePlace:
    def test_the_size_is_the_camera_size_of_the_shot(self, make_package: MakePackage) -> None:
        assert opened(make_package).size == "medium"

    def test_a_shot_with_no_camera_has_no_size(self, make_package: MakePackage) -> None:
        package = make_package()
        shot = replace(shot_of(package), camera=None)

        assert opening_of(package, shot).size is None

    def test_a_blank_size_is_no_size(self, make_package: MakePackage) -> None:
        assert opened(make_package, {"shots[1].camera.size": "  "}).size is None

    def test_a_place_with_a_light_gives_the_faces_a_light_of_the_scene(
        self, make_package: MakePackage
    ) -> None:
        assert opened(make_package).scene_light is True

    @pytest.mark.parametrize("lighting", [None, "", "   "])
    def test_a_place_with_no_light_written_gives_none(
        self, make_package: MakePackage, lighting: str | None
    ) -> None:
        assert opened(make_package, {"locations[0].lighting": lighting}).scene_light is False


class TestThePeopleInTheFrame:
    def test_a_staged_character_is_in_the_frame_with_the_anchors_the_take_prompts_write(
        self, make_package: MakePackage
    ) -> None:
        [person] = opened(make_package).people

        assert person.name == "The fisherman"
        assert person.identity[0].startswith(f"The fisherman: {FISHERMAN_ANCHORS}")
        assert person.shows_face is True

    @pytest.mark.parametrize(
        ("staging", "seen"),
        [
            (turned("away"), False),
            (turned("right", "back"), False),
            (turned("camera"), True),
            (turned("left", "profile"), True),
        ],
    )
    def test_a_face_is_seen_unless_it_is_turned_away_or_to_the_back(
        self, make_package: MakePackage, staging: dict[str, object], seen: bool
    ) -> None:
        [person] = opened(make_package, staging).people

        assert person.shows_face is seen

    def test_a_look_the_shot_names_dresses_the_person(self, make_package: MakePackage) -> None:
        edits = {**LOOKS, "shots[1].looks": [TOWN["id"]]}

        [person] = opened(make_package, edits).people

        assert "dark wool suit" in person.identity[0]
        assert "yellow oilskin coat" not in person.identity[0]

    def test_people_come_in_the_order_of_the_staging_and_a_prop_is_no_person(
        self, make_package: MakePackage
    ) -> None:
        mara = {"id": "mara", "screen": "right", "facing": "left"}
        boat = {"id": "boat", "screen": "center", "facing": "left"}
        edits = {
            **adding("characters", MARA),
            "shots[1].staging.subjects": lambda old: [mara, boat, *old],
        }

        people = opened(make_package, edits).people

        assert [person.name for person in people] == ["Mara", "The fisherman"]

    def test_a_shot_with_no_staging_names_its_characters_and_knows_no_face(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()
        shot = replace(shot_of(package), staging=None)

        people = opening_of(package, shot).people

        assert [(person.name, person.shows_face) for person in people] == [("The fisherman", False)]

    def test_a_shot_with_nobody_staged_has_nobody_in_the_frame(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        assert opening_of(package, shot_of(package, "s01")).people == ()

    def test_a_character_with_no_anchors_is_in_the_frame_and_says_nothing_of_themselves(
        self, make_package: MakePackage
    ) -> None:
        [person] = opened(make_package, {"characters[0].identity_anchors": None}).people

        assert person == Person("The fisherman", (), True)
