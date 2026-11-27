"""A floor plan becomes boxes and cameras in three.js terms, with the camera maths right."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from dramakit.blockout_scene import (
    COLOURS,
    ViewKind,
    added_cameras,
    box_of,
    build_scene,
    eye_view,
    iso_view,
    up_for,
    vertical_fov_deg,
)
from dramakit.export_frame import Frame
from dramakit.floor_plan import FloorPlan, PieceKind, PlanCamera, PlanPiece, PlanPoint

PORTRAIT = Frame(720, 1280)


CHAIR = PlanPiece(
    id="chair",
    kind=PieceKind.FURNITURE,
    x_m=2.0,
    y_m=3.0,
    width_m=0.5,
    depth_m=0.6,
    height_m=0.9,
)
DOOR = PlanCamera(
    id="door",
    at=PlanPoint(x_m=1.0, y_m=1.0, z_m=1.6),
    looks_at=PlanPoint(x_m=4.0, y_m=5.0, z_m=1.2),
    lens_mm=35.0,
)


def camera(camera_id: str) -> PlanCamera:
    return replace(DOOR, id=camera_id)


def plan(*cameras: PlanCamera, pieces: tuple[PlanPiece, ...] = ()) -> FloorPlan:
    return FloorPlan(width_m=6, depth_m=8, pieces=pieces or (CHAIR,), cameras=cameras)


class TestBoxes:
    def test_a_piece_stands_on_its_height_with_north_as_minus_z(self) -> None:
        box = box_of(replace(CHAIR, z_m=0.4))

        assert box.centre == (2.0, 0.4 + 0.45, -3.0)
        assert box.size == (0.5, 0.9, 0.6)

    def test_facing_clockwise_from_north_turns_the_other_way_in_three_js(self) -> None:
        assert box_of(replace(CHAIR, facing_deg=90)).turn_deg == -90

    def test_people_and_furniture_mark_their_front_and_walls_do_not(self) -> None:
        assert box_of(replace(CHAIR, kind=PieceKind.PERSON)).marks_front
        assert not box_of(replace(CHAIR, kind=PieceKind.WALL)).marks_front

    def test_every_kind_has_a_colour_of_its_own(self) -> None:
        assert set(COLOURS) == set(PieceKind)
        assert len(set(COLOURS.values())) == len(PieceKind)


class TestLens:
    def test_a_frame_of_the_full_frame_shape_sees_the_24_mm_side_vertically(self) -> None:
        # On a 3:2 landscape frame, the vertical side is the 24 mm one: 2 atan(12 / f).
        assert vertical_fov_deg(50, Frame(1500, 1000)) == pytest.approx(
            math.degrees(2 * math.atan(12 / 50))
        )

    def test_portrait_sees_more_height_than_landscape_through_the_same_lens(self) -> None:
        assert vertical_fov_deg(35, PORTRAIT) > vertical_fov_deg(35, Frame(1280, 720))

    def test_a_lens_of_no_length_is_refused(self) -> None:
        with pytest.raises(ValueError, match="positive number of millimetres"):
            vertical_fov_deg(0, PORTRAIT)


class TestCameras:
    def test_a_plan_camera_becomes_an_eye_view_at_the_film_frame(self) -> None:
        view = eye_view(DOOR, PORTRAIT)

        assert (view.kind, view.position, view.target) == (
            ViewKind.EYE,
            (1.0, 1.6, -1.0),
            (4.0, 1.2, -5.0),
        )
        assert (view.width, view.height, view.half_height_m) == (720, 1280, None)

    def test_a_camera_looking_straight_down_keeps_north_up(self) -> None:
        assert up_for((3.0, 5.0, -3.0), (3.0, 0.0, -3.0)) == (0.0, 0.0, -1.0)
        assert up_for((0.0, 1.6, 0.0), (3.0, 1.0, -3.0)) == (0.0, 1.0, 0.0)

    def test_a_camera_on_the_point_it_looks_at_is_refused(self) -> None:
        here = PlanPoint(x_m=1, y_m=1, z_m=1)

        with pytest.raises(ValueError, match="looks at the point it stands on"):
            eye_view(replace(DOOR, at=here, looks_at=here), PORTRAIT)

    @pytest.mark.parametrize(
        ("given", "added"),
        [
            pytest.param((), ["from-south", "from-west"], id="none given"),
            pytest.param(("door",), ["from-south"], id="one given"),
            pytest.param(("door", "window"), [], id="two given"),
            pytest.param(("from-south",), ["from-west"], id="a given name is not taken twice"),
        ],
    )
    def test_cameras_are_added_until_there_are_two(
        self, given: tuple[str, ...], added: list[str]
    ) -> None:
        made = added_cameras(plan(*(camera(name) for name in given)))

        assert [each.id for each in made] == added
        assert all(each.at.z_m == 1.6 for each in made)


class TestIsometric:
    def test_the_whole_floor_and_the_tallest_piece_fit_the_frame(self) -> None:
        tall = replace(CHAIR, id="tower", x_m=6.0, y_m=8.0, height_m=5.0)
        floor = plan(pieces=(CHAIR, tall))

        view = iso_view(floor, PORTRAIT)

        assert (view.width, view.height) == (1280, 720)
        assert view.half_height_m is not None
        forward = _unit(_minus(view.target, view.position))
        right = _unit(_cross(forward, view.up))
        up = _cross(right, forward)
        half_width = view.half_height_m * view.width / view.height
        for corner in [(x, y, z) for x in (0, 6) for y in (0, 5) for z in (0, -8)]:
            offset = _minus((float(corner[0]), float(corner[1]), float(corner[2])), view.target)
            assert abs(_dot(offset, right)) <= half_width
            assert abs(_dot(offset, up)) <= view.half_height_m


class TestScene:
    def test_the_isometric_view_comes_first_then_one_per_camera(self) -> None:
        scene = build_scene(plan(camera("door"), camera("window")), PORTRAIT)

        assert [view.id for view in scene.views] == ["iso", "door", "window"]
        assert scene.views[0].file_name == "iso.png"

    def test_the_json_the_page_reads_holds_the_floor_and_the_boxes(self) -> None:
        scene = build_scene(plan(DOOR), PORTRAIT)

        shown = scene.as_json()

        assert shown["floor"] == {"width_m": 6, "depth_m": 8}
        assert shown["boxes"] == [
            {
                "id": "chair",
                "centre": (2.0, 0.45, -3.0),
                "size": (0.5, 0.9, 0.6),
                "turn_deg": -0.0,
                "colour": COLOURS[PieceKind.FURNITURE],
                "marks_front": True,
            }
        ]


Vec = tuple[float, float, float]


def _minus(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vec) -> Vec:
    length = math.sqrt(_dot(a, a))
    return (a[0] / length, a[1] / length, a[2] / length)
