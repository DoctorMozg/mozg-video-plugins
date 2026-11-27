"""The doors and windows a place's light comes through that a plan camera does not see."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.export_frame import Frame
from dramakit.package import Package
from dramakit.plan_sight import Sight, out_of_view, sight_of, unseen_openings
from export_docs import Json, adding

MakePackage = Callable[..., Package]

PORTRAIT = Frame(720, 1280)
PIECES = "locations[0].floor_plan.pieces"
# The camera pier-west stands at (11, 8) and looks east at (17, 9).
BEHIND: Json = {
    "id": "shed-window",
    "kind": "window",
    "x_m": 4,
    "y_m": 8,
    "width_m": 1.2,
    "depth_m": 0.2,
    "height_m": 1,
}
AHEAD: Json = {**BEHIND, "id": "harbour-gate", "kind": "door", "x_m": 25, "y_m": 9}
VIEW: Json = {
    "id": "harbour-pier-view",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The pier from its west end.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {
        "side": "a",
        "size": "medium",
        "angle": "eye",
        "faces": "the pier",
        "plan_camera": "pier-west",
    },
}
LIT = "locations[0].lighting"


def sight(make_package: MakePackage, edits: Json) -> tuple[Package, Sight]:
    package = make_package({**adding("assets", VIEW), **edits})
    found = sight_of(package, "harbour-pier-view", PORTRAIT)
    assert found is not None
    return package, found


def unseen(make_package: MakePackage, edits: Json) -> tuple[str, ...]:
    return unseen_openings(*sight(make_package, edits))


class TestWhatTheCameraDoesNotSee:
    def test_an_opening_behind_the_camera_that_the_light_names_is_unseen(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            **adding(PIECES, BEHIND, AHEAD),
            LIT: "dawn through the shed window and harbour gate",
        }

        assert unseen(make_package, edits) == ("the shed window",)

    def test_an_opening_the_light_does_not_name_is_left_alone(
        self, make_package: MakePackage
    ) -> None:
        edits = {**adding(PIECES, BEHIND), LIT: "low sun through thin mist"}

        assert unseen(make_package, edits) == ()

    def test_an_opening_whose_near_end_reaches_into_the_picture_counts_as_seen(
        self, make_package: MakePackage
    ) -> None:
        # Portrait at 35 mm sees about 17 degrees either side; this window's centre lies 19.5
        # degrees off, and its near end inside.
        edge = {**BEHIND, "x_m": 16.25, "y_m": 10.91, "width_m": 2}
        narrow = {**edge, "width_m": 0.2}
        lit = {LIT: "light through the shed window"}

        assert unseen(make_package, {**adding(PIECES, edge), **lit}) == ()
        assert unseen(make_package, {**adding(PIECES, narrow), **lit}) == ("the shed window",)

    def test_an_opening_beside_the_camera_is_unseen(self, make_package: MakePackage) -> None:
        beside = {**BEHIND, "x_m": 12, "y_m": 15}
        edits = {**adding(PIECES, beside), LIT: "light through the shed window"}

        assert unseen(make_package, edits) == ("the shed window",)

    def test_an_opening_that_stands_for_a_prop_is_named_as_the_prop(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            **adding(PIECES, {**BEHIND, "of": "boat"}),
            LIT: "light off the small blue boat",
        }

        assert unseen(make_package, edits) == ("the small blue boat",)

    def test_the_view_own_light_replaces_the_place_light(self, make_package: MakePackage) -> None:
        edits = {
            **adding(PIECES, BEHIND),
            LIT: "light through the shed window",
            "assets[2].place_view.light": "flat grey daylight",
        }

        assert unseen(make_package, edits) == ()


class TestTheSight:
    def test_an_asset_with_no_plan_camera_has_none(self, make_package: MakePackage) -> None:
        package = make_package(
            adding("assets", {**VIEW, "place_view": {**VIEW["place_view"], "plan_camera": None}})
        )

        assert sight_of(package, "harbour-pier-view", PORTRAIT) is None

    @pytest.mark.parametrize("asset_id", [None, "harbour-plate", "no-such-asset"])
    def test_an_asset_that_is_no_view_has_none(
        self, make_package: MakePackage, asset_id: str | None
    ) -> None:
        assert sight_of(make_package(adding("assets", VIEW)), asset_id, PORTRAIT) is None


class TestTheSentence:
    def test_one_opening(self) -> None:
        assert out_of_view(["the shed window"]) == [
            "The shed window is out of view, behind or beside the camera: its light falls into "
            "the picture, but it does not appear in it."
        ]

    def test_two_openings(self) -> None:
        assert out_of_view(["the shed window", "the harbour gate"]) == [
            "The shed window and the harbour gate are out of view, behind or beside the camera: "
            "their light falls into the picture, but they do not appear in it."
        ]

    def test_none_says_nothing(self) -> None:
        assert out_of_view([]) == []
