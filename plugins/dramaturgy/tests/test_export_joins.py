"""The joints between the takes of a package: which shots join, where in each take, and what
carries across.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import pytest
from dramakit.export_joins import Joint, joins_by_request, joints_of
from dramakit.package import Package
from fixtures_package import MakePackage
from insert_docs import insert_of, with_inserts

Json = dict[str, Any]
Joints = Callable[..., dict[str, list[Json]]]

# Each shot of harbour-morning, and the first insert the tests add, makes its own take on the
# request named after it.
REQUESTS = {shot: f"take-{shot}" for shot in ("s01", "s02", "s03", "s04", "i1")}
SUN = {"source": "low sun", "side": "left"}
# s01 asks for an 8 s take and plays its first 4 s; s02 plays the rest of that take.
TWO_WINDOWS = {
    "shots[0].take_s": 8,
    "shots[1].take_from": "s01",
    "shots[1].in_s": 4,
    "shots[1].out_s": 8,
}


def built(package: Package, requests: Mapping[str, str] = REQUESTS) -> tuple[Joint, ...]:
    return joints_of(package, requests, package.takes)


@pytest.fixture
def joins(make_package: MakePackage) -> Joints:
    """The join entries of each request of the edited harbour example."""

    def run(
        edits: Mapping[str, object] | None = None, requests: Mapping[str, str] = REQUESTS
    ) -> dict[str, list[Json]]:
        return joins_by_request(built(make_package(edits), requests))

    return run


def ids(package: Package, requests: Mapping[str, str] = REQUESTS) -> list[str]:
    return [joint.id for joint in built(package, requests)]


def entry(found: dict[str, list[Json]], request: str, joint: str) -> Json:
    return next(each for each in found[request] if each["id"] == joint)


class TestTheJointsOfTheExample:
    def test_each_cut_within_a_scene_and_the_continuous_joint_join_in_play_order(
        self, make_package: MakePackage
    ) -> None:
        found = [(joint.id, joint.kind.value) for joint in built(make_package())]

        assert found == [
            ("s01-to-s02", "cut"),
            ("s02-to-s03", "continuous"),
            ("s03-to-s04", "cut"),
        ]

    def test_the_two_sides_name_each_other_and_stand_on_either_side(self, joins: Joints) -> None:
        found = joins()

        before, after = (
            entry(found, "take-s01", "s01-to-s02"),
            entry(found, "take-s02", "s01-to-s02"),
        )
        assert {key: before[key] for key in ("with", "shot", "with_shot", "side", "at_s")} == {
            "with": "take-s02",
            "shot": "s01",
            "with_shot": "s02",
            "side": "before",
            "at_s": 4,
        }
        assert {key: after[key] for key in ("with", "shot", "with_shot", "side", "at_s")} == {
            "with": "take-s01",
            "shot": "s02",
            "with_shot": "s01",
            "side": "after",
            "at_s": 0,
        }
        assert before["carried"] == after["carried"]

    def test_a_continuous_joint_into_the_next_scene_names_the_scene_of_each_side(
        self, joins: Joints
    ) -> None:
        found = joins()

        assert [
            entry(found, "take-s02", "s02-to-s03")["scene"],
            entry(found, "take-s03", "s02-to-s03")["scene"],
        ] == ["sc1", "sc2"]

    def test_each_side_names_the_camera_side_of_its_own_shot(self, joins: Joints) -> None:
        found = joins()

        assert [
            entry(found, "take-s03", "s03-to-s04")["axis"],
            entry(found, "take-s04", "s03-to-s04")["axis"],
        ] == ["a", "b"]

    def test_a_shot_with_no_staging_names_no_axis(self, joins: Joints) -> None:
        found = joins({"shots[0].staging": None})

        assert "axis" not in entry(found, "take-s01", "s01-to-s02")


class TestWhichShotsJoin:
    def test_a_cut_into_the_next_scene_is_no_joint(self, make_package: MakePackage) -> None:
        package = make_package({"shots[2].transition": "cut"})

        assert ids(package) == ["s01-to-s02", "s03-to-s04"]

    def test_a_continuous_shot_joins_the_shot_it_names_and_not_the_one_before(
        self, make_package: MakePackage
    ) -> None:
        package = make_package(
            {"shots[3].transition": "continuous", "shots[3].continuity_from": "s02"}
        )

        assert ids(package) == ["s01-to-s02", "s02-to-s03", "s02-to-s04"]

    def test_a_continuous_shot_whose_source_does_not_play_before_it_joins_nothing(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({"shots[2].continuity_from": "s04"})

        assert ids(package) == ["s01-to-s02", "s03-to-s04"]

    @pytest.mark.parametrize("origin", ["title", "still"])
    def test_a_neighbour_with_no_generated_take_joins_nothing(
        self, make_package: MakePackage, origin: str
    ) -> None:
        package = make_package({"shots[1].origin": origin})

        assert ids(package) == ["s03-to-s04"]

    def test_a_shot_whose_take_has_no_request_joins_nothing(
        self, make_package: MakePackage
    ) -> None:
        requests = {shot: name for shot, name in REQUESTS.items() if shot != "s02"}

        assert ids(make_package(), requests) == ["s03-to-s04"]


class TestTwoWindowsOfOneTake:
    def test_both_sides_sit_on_the_request_of_the_take_where_its_windows_meet(
        self, joins: Joints
    ) -> None:
        found = joins(TWO_WINDOWS)

        sides = [each for each in found["take-s01"] if each["id"] == "s01-to-s02"]
        assert [(each["shot"], each["with"], each["side"], each["at_s"]) for each in sides] == [
            ("s01", "take-s01", "before", 4),
            ("s02", "take-s01", "after", 4),
        ]

    def test_a_reuse_joins_the_next_shot_from_the_out_point_of_its_window(
        self, joins: Joints
    ) -> None:
        side = entry(joins(TWO_WINDOWS), "take-s01", "s02-to-s03")

        assert (side["shot"], side["with"], side["at_s"]) == ("s02", "take-s03", 8)
        assert "take-s02" not in joins(TWO_WINDOWS)


class TestInserts:
    def test_an_insert_is_cut_into_and_out_of_its_anchor(self, joins: Joints) -> None:
        found = joins(with_inserts(insert_of("s02", 1)))

        sides = [
            (each["id"], each["shot"], each["side"], each["kind"], each["at_s"])
            for request in ("take-s02", "take-i1")
            for each in found[request]
            if "i1" in each["id"]
        ]
        assert sides == [
            ("s02-to-i1", "s02", "before", "cut", 1),
            ("i1-to-s02", "s02", "after", "cut", 3),
            ("s02-to-i1", "i1", "after", "cut", 0),
            ("i1-to-s02", "i1", "before", "cut", 2),
        ]

    @pytest.mark.parametrize(
        ("at_s", "joint"), [(0, "i1-to-s02"), (2, "s02-to-i1")], ids=["at the start", "to the end"]
    )
    def test_a_cut_where_the_anchor_is_not_on_screen_is_left_out(
        self, make_package: MakePackage, at_s: float, joint: str
    ) -> None:
        package = make_package(with_inserts(insert_of("s02", at_s)))

        assert [each for each in ids(package) if "i1" in each] == [joint]

    def test_an_insert_over_a_title_joins_nothing(self, make_package: MakePackage) -> None:
        package = make_package({**with_inserts(insert_of("s02", 1)), "shots[1].origin": "title"})

        assert not [each for each in ids(package) if "i1" in each]

    def test_only_the_cut_back_carries_the_end_of_the_insert(self, joins: Joints) -> None:
        found = joins(with_inserts(insert_of("s02", 1)))

        assert "carried" not in entry(found, "take-i1", "s02-to-i1")
        assert entry(found, "take-i1", "i1-to-s02")["carried"] == [
            "the sun is above the mist and the water turns gold"
        ]


class TestWhatCarries:
    def test_a_joint_carries_states_clothes_props_and_the_end_state_in_that_order(
        self, joins: Joints
    ) -> None:
        carried = entry(joins(), "take-s03", "s03-to-s04")["carried"]

        assert carried == [
            "the condition of boat at level 0",
            "Small blue boat",
            "the boat is a body length from the pier and he is seated",
        ]

    def test_the_clothes_of_a_person_in_both_shots_carry(self, joins: Joints) -> None:
        carried = entry(joins(), "take-s02", "s02-to-s03")["carried"]

        assert carried[0] == "The fisherman wears yellow oilskin coat, dark trousers, rubber boots"

    def test_a_look_worn_in_the_earlier_shot_gives_its_clothes(self, joins: Joints) -> None:
        edits = {
            "characters[0].looks": [{"id": "fisherman-dry", "outfit": "grey wool jumper"}],
            "shots[1].looks": ["fisherman-dry"],
        }

        carried = entry(joins(edits), "take-s02", "s02-to-s03")["carried"]

        assert carried[0] == "The fisherman wears grey wool jumper"

    @pytest.mark.parametrize(
        ("tracked", "kept"),
        [
            ({"id": "boat", "state": "position", "level": 1}, False),
            ({"id": "boat", "state": "position", "level": 1, "scope": "film"}, True),
            ({"id": "boat", "state": "condition", "level": 0}, True),
            ({"id": "boat", "state": "condition", "level": 0, "scope": "scene"}, False),
        ],
        ids=["scene by its name", "film as written", "film by its name", "scene as written"],
    )
    def test_into_the_next_scene_only_a_state_of_the_film_carries(
        self, joins: Joints, tracked: Json, kept: bool
    ) -> None:
        carried = entry(joins({"shots[1].tracked": [tracked]}), "take-s02", "s02-to-s03")["carried"]

        assert (f"the {tracked['state']} of boat at level {tracked['level']}" in carried) is kept

    def test_within_a_scene_a_state_of_the_scene_carries(self, joins: Joints) -> None:
        position = {"id": "boat", "state": "position", "level": 1}
        edits = {"shots[2].tracked": lambda old: [*old, position]}

        carried = entry(joins(edits), "take-s03", "s03-to-s04")["carried"]

        assert "the position of boat at level 1" in carried

    def test_a_prop_only_the_earlier_shot_shows_does_not_carry(self, joins: Joints) -> None:
        carried = entry(joins({"shots[3].props": None}), "take-s03", "s03-to-s04")["carried"]

        assert "Small blue boat" not in carried


class TestTheLight:
    @pytest.mark.parametrize(
        ("written", "from_b"),
        [
            ("left", "right"),
            ("right", "left"),
            ("front", "back"),
            ("back", "front"),
            ("above", "above"),
        ],
    )
    def test_a_shot_on_side_b_sees_the_light_turned_round(
        self, joins: Joints, written: str, from_b: str
    ) -> None:
        found = joins({"locations[0].light": [{"source": "low sun", "side": written}]})

        assert [
            entry(found, "take-s03", "s03-to-s04")["light"],
            entry(found, "take-s04", "s03-to-s04")["light"],
        ] == [[{"source": "low sun", "side": written}], [{"source": "low sun", "side": from_b}]]

    def test_a_shot_with_no_staging_sees_it_from_side_a(self, joins: Joints) -> None:
        found = joins({"locations[0].light": [SUN], "shots[3].staging": None})

        assert entry(found, "take-s04", "s03-to-s04")["light"] == [SUN]

    def test_a_place_with_no_light_named_writes_none(self, joins: Joints) -> None:
        assert "light" not in entry(joins(), "take-s04", "s03-to-s04")
