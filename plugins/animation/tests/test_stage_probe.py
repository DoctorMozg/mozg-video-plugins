"""The stage probe: each rule on hand-made moments, then planted faults in a real Chrome."""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.app import main
from animkit.errors import GraphicsError
from animkit.graphics import GraphicsRenderer
from animkit.render import StageRenderer
from animkit.stage_model import Stage, StageReader
from animkit.stage_probe import (
    INSPECT,
    Box,
    CameraIn,
    CardCrossing,
    Moment,
    ObjectView,
    StageProbe,
    StageProbeError,
    camera_room,
    card_crossings,
    every_frame_times,
    exposure,
    layout,
    moving_ids,
    probe_moments,
    read_moment,
    scale,
    visibility,
)
from PIL import Image
from stage_builders import save_stage, stage_folder, write_glb

FRAME = 160 * 284


Vec = tuple[float, float, float]


def view(
    name: str, box: tuple[float, ...], pixels: int = 500, *, in_view: bool = True, yaw: float = 0.0
) -> ObjectView:
    low: Vec = (box[0], box[1], box[2])
    high: Vec = (box[3], box[4], box[5])
    pivot = ((low[0] + high[0]) / 2, (low[2] + high[2]) / 2)
    return ObjectView(
        id=name, box=Box(low, high, yaw, pivot), in_view=in_view, pixels=pixels, world=box
    )


# A wall 3 m long and 0.1 m thick, turned 45 degrees about its centre at the origin: its world
# axis-aligned box spans about 2.2 m each way, though the wall itself is a thin diagonal.
WALL = (-1.5, 0, -0.05, 1.5, 2, 0.05)


def moment(
    *objects: ObjectView,
    t: float = 0.0,
    camera: Vec = (0.0, 1.6, 8.0),
    centre: tuple[str, float] | None = None,
    crossing: frozenset[frozenset[str]] | None = None,
    card_crossing: tuple[CardCrossing, ...] | None = None,
    camera_in: dict[str, CameraIn] | None = None,
) -> Moment:
    return Moment(
        t=t,
        near=0.05,
        camera=camera,
        centre=centre,
        objects=objects,
        frame_px=FRAME,
        crossing=crossing,
        card_crossing=card_crossing,
        camera_in=camera_in,
    )


def png(colour: tuple[int, int, int, int], patch: tuple[int, int, int, int] | None = None) -> bytes:
    picture = Image.new("RGBA", (40, 40), colour)
    if patch is not None:
        picture.paste(Image.new("RGBA", (20, 20), patch), (0, 0))
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def stage_of(tmp_path: Path, data: dict[str, Any]) -> Stage:
    return StageReader().read(save_stage(tmp_path, data))


@pytest.fixture
def clean(tmp_path: Path) -> dict[str, Any]:
    """The builder stage seen front on, every object apart; a coloured box for the house, since
    an untextured glTF is pure white and clips under the room light."""
    stage = stage_folder(tmp_path)
    stage["size"] = [160, 284]
    stage["camera"] = {
        "intent": "wide",
        "fov_y": 38,
        "position": [0, 2.2, 11],
        "target": [0, 0.9, 0],
    }
    stage["objects"][0] = {
        "id": "house",
        "kind": "box",
        "size": [2.4, 2.4, 2.4],
        "colour": "#a89a86",
        "position": [0, 0, 0],
    }
    stage["objects"][3]["position"] = [1.2, 0, 1.6]
    return stage


class TestVisibility:
    def test_an_object_hidden_at_every_moment_is_a_fault_that_says_why(self) -> None:
        box = (0, 0, 0, 1, 1, 1)
        found = visibility(
            [moment(view("lamp", box, 0)), moment(view("lamp", box, 0), t=1)],
            exhaustive=True,
        )
        assert [(f.level, f.message) for f in found] == [
            ("fault", "lamp never shows: in view but hidden behind other objects")
        ]

    def test_an_object_outside_the_frame_is_named_so(self) -> None:
        found = visibility([moment(view("crate", (0, 0, 0, 1, 1, 1), 0, in_view=False))])
        assert found[0].level == "warning"
        assert found[0].message == (
            "crate does not show at any of 1 sampled moment(s): outside the frame"
        )

    def test_an_object_gone_for_part_of_the_take_or_a_speck_only_warns(self) -> None:
        box = (0, 0, 0, 1, 1, 1)
        found = visibility(
            [
                moment(view("a", box, 900), view("b", box, 3)),
                moment(view("a", box, 0), view("b", box, 5), t=1),
            ]
        )
        assert [(f.level, f.code, f.message) for f in found] == [
            ("warning", "unseen", "a does not show at 1 s"),
            ("warning", "speck", "b shows 5 px at most at the sampled moments"),
        ]


class TestCameraRoom:
    def test_a_camera_inside_an_object_or_under_the_ground_is_a_fault(self) -> None:
        inside = moment(view("house", (0, 0, 0, 1, 1, 1)), camera=(0.5, 0.02, 0.5))
        assert [f.message for f in camera_room([inside])] == [
            "the camera is inside house",
            "the camera is under the ground",
        ]

    def test_a_camera_in_a_turned_walls_corner_room_is_outside_it(self) -> None:
        wall = view("wall", WALL, yaw=45)
        assert camera_room([moment(wall, camera=(0.7, 1.0, 0.7))]) == []
        assert [f.message for f in camera_room([moment(wall, camera=(0.7, 1.0, -0.7))])] == [
            "the camera is inside wall"
        ]

    def test_a_camera_in_a_hollow_solids_box_but_clear_of_its_faces_is_no_fault(self) -> None:
        box = view("server-box", (0, 0, 0, 4, 1, 4))
        within = moment(box, camera=(2, 0.5, 2), camera_in={"server-box": CameraIn(False, 0.5)})
        assert camera_room([within]) == []

    def test_a_camera_shut_in_by_faces_or_at_a_face_is_a_fault(self) -> None:
        box = view("server-box", (0, 0, 0, 4, 1, 4))
        shut = moment(box, camera=(2, 0.5, 2), camera_in={"server-box": CameraIn(True, 0.5)})
        grazing = moment(box, camera=(2, 0.5, 2), camera_in={"server-box": CameraIn(False, 0.02)})
        assert [f.message for f in camera_room([shut, grazing])] == [
            "the camera is inside server-box",
            "the camera is 0.02 m from a face of server-box, within the near plane",
        ]

    def test_an_object_right_at_the_lens_warns(self) -> None:
        found = camera_room([moment(view("lamp", (0, 0, 0, 1, 1, 1)), centre=("lamp", 0.12))])
        assert [(f.level, f.message) for f in found] == [
            ("warning", "lamp is 0.12 m from the lens")
        ]


class TestLayout:
    @pytest.fixture
    def stage(self, tmp_path: Path) -> Stage:
        return stage_of(tmp_path, stage_folder(tmp_path))

    def test_overlap_is_found_except_between_an_object_and_its_support(self, stage: Stage) -> None:
        found = layout(
            stage,
            moment(
                view("house", (-1, 0, -1, 1, 2, 1)),
                view("crate", (-1.5, 0, -0.25, -0.9, 0.5, 0.25)),
                view("lamp", (-1.3, 0.5, -0.05, -1.2, 0.9, 0.05)),
                view("puppet", (0.5, 0, 0.9, 1.0, 1.1, 1.0)),
            ),
        )
        # The crate stands against the house and the lamp on the crate: supports, not overlaps.
        assert [f.message for f in found] == ["house and puppet overlap by 0.10 m, 1.10 m high"]

    def test_a_tilted_object_overlaps_its_support_and_may_dip_below_the_ground(
        self, tmp_path: Path
    ) -> None:
        data = stage_folder(tmp_path)
        data["objects"][1]["rotate"] = [0, 0, 40]
        # The crate against the house, tipped into it, its far corner below the ground.
        crate = view("crate", (-1.3, -0.1, -0.25, -0.7, 0.5, 0.25))

        found = layout(stage_of(tmp_path, data), moment(view("house", (-1, 0, -1, 1, 2, 1)), crate))

        assert [f.message for f in found] == ["house and crate overlap by 0.30 m, 0.50 m high"]

    @pytest.mark.parametrize(
        ("lamp", "crossing", "found"),
        [
            # The boxes overlap at the house's corner, but the meshes stay apart.
            ((0.8, 0, 0.8, 1.4, 0.4, 1.4), set(), []),
            ((0.8, 0, 0.8, 1.4, 0.4, 1.4), {"house", "lamp"},
             ["house and lamp overlap by 0.20 m, 0.40 m high; their meshes cross"]),
            # Wholly inside the house's box: a solid inside a shell crosses no triangle.
            ((-0.2, 0, -0.2, 0.2, 0.4, 0.2), set(),
             ["house and lamp overlap by 1.20 m, 0.40 m high"]),
        ],
    )  # fmt: skip
    def test_a_box_overlap_of_two_solids_stands_where_meshes_cross_or_one_holds_the_other(
        self, stage: Stage, lamp: tuple[float, ...], crossing: set[str], found: list[str]
    ) -> None:
        pairs = frozenset({frozenset(crossing)} if crossing else ())
        placed = moment(view("house", (-1, 0, -1, 1, 2, 1)), view("lamp", lamp), crossing=pairs)
        assert [f.message for f in layout(stage, placed)] == found

    def test_a_card_keeps_the_box_test_whatever_the_triangles_say(self, stage: Stage) -> None:
        card = view("puppet", (0.5, 0, 0.9, 1.0, 1.1, 1.0))
        placed = moment(view("house", (-1, 0, -1, 1, 2, 1)), card, crossing=frozenset())
        assert [f.message for f in layout(stage, placed)] == [
            "house and puppet overlap by 0.10 m, 1.10 m high"
        ]

    def test_a_card_beside_a_solid_is_judged_by_its_drawing_once_that_is_measured(
        self, stage: Stage
    ) -> None:
        card = view("puppet", (0.5, 0, 0.9, 1.0, 1.1, 1.0))
        placed = moment(view("house", (-1, 0, -1, 1, 2, 1)), card, card_crossing=())
        assert layout(stage, placed) == []

    @pytest.mark.parametrize(
        ("puppet", "found"),
        [
            # Inside the turned wall's axis-aligned box, beside the wall itself.
            ((0.5, 0, 0.5, 0.9, 0.4, 0.9), []),
            # Across the wall's line.
            ((-0.2, 0, -0.2, 0.2, 0.4, 0.2), ["house and puppet overlap by 0.33 m, 0.40 m high"]),
        ],
    )
    def test_a_turned_box_overlaps_only_where_it_stands(
        self, stage: Stage, puppet: tuple[float, ...], found: list[str]
    ) -> None:
        placed = moment(view("house", WALL, yaw=45), view("puppet", puppet))
        assert [f.message for f in layout(stage, placed)] == found

    def test_floating_and_sunken_objects_warn(self, stage: Stage) -> None:
        found = layout(
            stage,
            moment(
                view("house", (-1, 0, -1, 1, 2, 1)),
                view("crate", (-3, 0.4, -0.25, -2.5, 0.9, 0.25)),
                view("lamp", (-1.5, 2.0, -0.05, -1.4, 2.4, 0.05)),
                view("puppet", (2, -0.3, 2, 2.5, 0.8, 2.1)),
            ),
        )
        assert [f.message for f in found] == [
            "crate floats 0.40 m above what is under it",
            "lamp floats 2.00 m above what is under it",
            "puppet sinks 0.30 m into the ground",
        ]

    def test_a_lifted_object_may_float(self, tmp_path: Path) -> None:
        data = stage_folder(tmp_path)
        data["objects"][3]["position"] = [1.2, 0.5, 1]
        placed = moment(
            view("house", (-1, 0, -1, 1, 2, 1)),
            view("crate", (-1.5, 0, -0.2, -1.0, 0.5, 0.2)),
            view("lamp", (-1.3, 0.5, 0, -1.2, 0.9, 0.1)),
            view("puppet", (2, 0.5, 2, 2.5, 1.6, 2.1)),
        )
        assert layout(stage_of(tmp_path, data), placed) == []


class TestMotion:
    def test_later_moments_check_only_what_moves(self, tmp_path: Path) -> None:
        data = stage_folder(tmp_path)
        data["objects"][3]["keys"] = [{"t": 0.5, "x": 3, "z": 1}]
        later = moment(
            view("house", (-1, 0, -1, 1, 2, 1)),
            view("crate", (-3, 0.4, -0.25, -2.5, 0.9, 0.25)),
            view("lamp", (-2.8, 0.9, -0.05, -2.7, 1.3, 0.05)),
            view("puppet", (2.8, -0.2, 0.9, 3.2, 0.9, 1.1)),
            t=0.5,
        )
        stage = stage_of(tmp_path, data)

        found = layout(stage, later, moving_ids(stage))

        # The crate floats here too, but it does not move, so the first moment reports it.
        assert [(f.message, f.at) for f in found] == [("puppet sinks 0.20 m into the ground", 0.5)]

    def test_what_rests_on_a_moving_object_moves_with_it(self, tmp_path: Path) -> None:
        data = stage_folder(tmp_path)
        data["objects"][0]["keys"] = [{"t": 1, "x": 2, "z": 0}]
        assert moving_ids(stage_of(tmp_path, data)) == {"house", "crate", "lamp"}

    def test_an_object_keyed_to_lift_may_float(self, tmp_path: Path) -> None:
        data = stage_folder(tmp_path)
        data["objects"][3]["keys"] = [{"t": 0.3, "y": 0.6}, {"t": 0.6, "y": 0}]
        hop = moment(view("puppet", (1, 0.6, 1, 1.5, 1.7, 1.1)), t=0.3)
        stage = stage_of(tmp_path, data)
        assert layout(stage, hop, moving_ids(stage)) == []


class TestScaleAndExposure:
    def test_an_object_far_off_the_median_height_warns(self) -> None:
        found = scale(
            moment(
                view("a", (0, 0, 0, 1, 1, 1)),
                view("b", (0, 0, 0, 1, 1.2, 1)),
                view("tower", (0, 0, 0, 1, 40, 1)),
            )
        )
        assert [f.message for f in found] == [
            "tower is 40.00 m against a median of 1.20 m; check its scale"
        ]

    @pytest.mark.parametrize(
        ("picture", "message"),
        [
            (png((0, 0, 0, 0)), "nothing opaque is drawn"),
            (png((120, 110, 100, 255)), "the frame is one flat colour"),
            (png((120, 110, 100, 255), (255, 255, 255, 255)), "25% of the scene is clipped white"),
            (png((120, 110, 100, 255), (2, 2, 2, 255)), "25% of the scene is crushed black"),
        ],
    )
    def test_blank_clipped_and_crushed_frames(self, picture: bytes, message: str) -> None:
        assert [f.message for f in exposure(picture, 0.0)] == [message]

    def test_the_backdrop_colour_is_not_counted_as_clipping(self) -> None:
        assert exposure(png((255, 255, 255, 255), (120, 110, 100, 255)), 0.0, "#ffffff") == []


class TestProbe:
    def test_moments_default_to_the_first_middle_and_last_frames(self, tmp_path: Path) -> None:
        assert probe_moments(stage_of(tmp_path, stage_folder(tmp_path))) == (
            0.0,
            11 / 24,
            23 / 24,
        )

    def test_moments_add_every_key_time_held_to_the_last_frame(self, tmp_path: Path) -> None:
        data = stage_folder(tmp_path)
        data["objects"][3]["keys"] = [{"t": 0.3, "x": 0, "z": 1}, {"t": 1, "x": 1, "z": 1}]
        assert probe_moments(stage_of(tmp_path, data)) == (
            0.0,
            7 / 24,
            8 / 24,
            9 / 24,
            11 / 24,
            23 / 24,
        )

    @pytest.mark.parametrize(
        ("fps", "duration", "count"),
        [(24, 0.10417, 2), ("24000/1001", 1.0, 24)],
    )
    def test_every_frame_uses_the_same_count_and_grid_as_render(
        self, tmp_path: Path, fps: int | str, duration: float, count: int
    ) -> None:
        data = stage_folder(tmp_path)
        data.update(fps=fps, duration_s=duration)
        data["camera"]["keys"] = []
        stage = stage_of(tmp_path, data)
        frames = every_frame_times(stage)

        assert frames == tuple(float(index / stage.fps) for index in range(count))
        assert probe_moments(stage)[-1] == frames[-1]

    def test_a_moment_past_the_take_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(StageProbeError, match="within 0 to 1 s"):
            StageProbe(GraphicsRenderer()).probe(stage_of(tmp_path, stage_folder(tmp_path)), [2.0])

    def test_a_page_that_fails_is_one_fault(self, tmp_path: Path) -> None:
        class Broken(GraphicsRenderer):
            def sample(self, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - mirrors sample
                raise GraphicsError("stage3d.html failed while rendering: TypeError: boom")

        report = StageProbe(Broken()).probe(stage_of(tmp_path, stage_folder(tmp_path)))

        assert [(f.level, f.code) for f in report.findings] == [("fault", "page")]
        assert "boom" in report.findings[0].message


@requires_tools
class TestCardCrossings:
    def test_one_fault_per_pair_at_its_first_moment_with_its_count(self) -> None:
        through = CardCrossing("puppet", "ladder", (12, 40), (0.1, 0.5, 1.0))

        [found] = card_crossings([(0.0, ()), (0.5, (through,)), (1.0, (through,))])

        assert (found.level, found.code, found.at) == ("fault", "card_cross", 0.5)
        assert found.message == (
            "ladder passes through the drawing of puppet at 2 of 3 moment(s), "
            "first at card pixel (12, 40)"
        )

    def test_a_moment_without_the_test_reports_nothing(self) -> None:
        assert card_crossings([(0.0, None)]) == []

    def test_every_frame_is_each_frame_start_of_the_take(self, tmp_path: Path) -> None:
        frames = every_frame_times(stage_of(tmp_path, stage_folder(tmp_path)))

        assert len(frames) == 24
        assert (frames[0], frames[1], frames[-1]) == pytest.approx((0, 1 / 24, 23 / 24), abs=1e-6)


class TestInChrome:
    def test_the_clean_stage_has_nothing_to_report(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        report = StageProbe().probe(stage_of(tmp_path, clean))
        assert [f.line() for f in report.findings] == []

    def test_planted_faults_are_each_caught(self, tmp_path: Path, clean: dict[str, Any]) -> None:
        # From the right, the house hides the lamp on the crate at its left; the puppet stands
        # in the house; a box beyond the crate's edge floats; the camera ends inside the house.
        clean["camera"].update(position=[9, 2.2, 0], keys=[{"t": 1, "position": [0.2, 1, 0.3]}])
        clean["objects"][3]["position"] = [0.8, 0, 1.0]
        shelf = {"id": "shelf", "kind": "box", "size": [0.3, 0.1, 0.3], "colour": "#806040"}
        clean["objects"].append({**shelf, "on": "crate", "position": [0, 0, 0.8]})

        report = StageProbe().probe(stage_of(tmp_path, clean))
        codes = {(f.level, f.code, f.message.split(" ")[0]) for f in report.findings}

        assert ("warning", "unseen", "lamp") in codes
        assert ("fault", "camera", "the") in codes
        assert ("fault", "card_cross", "house") in codes
        assert ("warning", "floats", "shelf") in codes

    def test_a_card_pushed_into_the_house_is_a_card_crossing_and_no_overlap(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # Its centre 0.4 m inside the house's front face, which cuts across the drawn figure.
        clean["objects"][3]["position"] = [1.2, 0, 0.8]

        report = StageProbe().probe(stage_of(tmp_path, clean))

        assert [(f.code, f.message.split(" (")[0]) for f in report.findings] == [
            ("card_cross", "house passes through the drawing of puppet at 3 of 3 moment(s), "
             "first at card pixel")
        ]  # fmt: skip

    @pytest.mark.parametrize(("open_top", "shut_in"), [(True, False), (False, True)])
    def test_a_camera_rising_out_of_an_open_box_is_inside_only_a_lidded_one(
        self, tmp_path: Path, clean: dict[str, Any], open_top: bool, shut_in: bool
    ) -> None:
        write_glb(tmp_path / "box.glb", open_top=open_top)
        clean["objects"][0] = {"id": "house", "kind": "mesh", "file": "box.glb", "height": 2.4}
        clean["camera"].update(position=[0, 1.0, 0], keys=[{"t": 1, "position": [0, 5, 7]}])

        report = StageProbe().probe(stage_of(tmp_path, clean))

        inside = [f for f in report.findings if f.message == "the camera is inside house"]
        assert bool(inside) == shut_in
        assert all(f.at == 0 for f in inside)
        assert not [f for f in report.findings if "from a face of house" in f.message]

    def test_a_box_passing_through_between_moments_is_caught_only_on_every_frame(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # It slides from x -4 to 4 over the take, through the puppet at x 1.2 near 0.65 s, between
        # the moments 0.48 and 0.96 s.
        slider = {"id": "slider", "kind": "box", "size": [0.2, 0.2, 0.2], "colour": "#506070"}
        slider |= {"position": [-4, 0.4, 1.6], "keys": [{"t": 1, "x": 4, "ease": "linear"}]}
        clean["objects"].append(slider)
        stage = stage_of(tmp_path, clean)

        moments = StageProbe().probe(stage)
        frames = StageProbe().probe(stage, every_frame=True)

        assert moments.visibility_coverage == frames.visibility_coverage == "sampled"
        assert moments.card_coverage == "sampled"
        assert frames.card_coverage == "every frame"
        assert [f.code for f in moments.findings if f.code == "card_cross"] == []
        [found] = [f for f in frames.findings if f.code == "card_cross"]
        assert found.message.startswith("slider passes through the drawing of puppet at ")
        assert " of 24 frame(s)" in found.message
        assert found.at is not None
        assert 0.5 < found.at < 0.8

    def test_a_box_at_a_clear_corner_and_a_card_on_a_box_are_no_crossing(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # A small box through the puppet's top left corner, where its ellipse is transparent; a
        # second card stands on a plinth, its feet on the plinth's top.
        corner = {"id": "nub", "kind": "box", "size": [0.1, 0.1, 0.1], "colour": "#506070"}
        plinth = {"id": "plinth", "kind": "box", "size": [0.6, 0.3, 0.6], "colour": "#806040"}
        doll = {"id": "doll", "kind": "card", "image": "puppet.png", "height": 0.5, "on": "plinth"}
        clean["objects"] += [
            {**corner, "position": [0.97, 0.95, 1.6]},
            {**plinth, "position": [-2.2, 0, 1.6]},
            doll,
        ]
        graphics = GraphicsRenderer()
        job = StageRenderer(graphics).job(stage_of(tmp_path, clean))

        [sample] = graphics.sample(job, (0.0,), probe=INSPECT)

        assert sample.probe["card_crossing"] == []

    def test_a_lever_tips_about_its_hub_and_stays_on_its_mount(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        lever = {"id": "lever", "kind": "box", "size": [0.1, 1, 0.1], "colour": "#d06050"}
        lever |= {"against": "house", "side": "right", "keys": [{"t": 1, "pitch": 55}]}
        clean["objects"].append(lever)
        graphics = GraphicsRenderer()
        job = StageRenderer(graphics).job(stage_of(tmp_path, clean))

        start, end = (
            next(o.box for o in read_moment(s.probe, None).objects if o.id == "lever")
            for s in graphics.sample(job, (0.0, 1.0), probe=INSPECT)
        )

        assert start.pivot == pytest.approx(end.pivot, abs=1e-6)
        assert (start.high[1], start.high[2]) == pytest.approx((1, 0.05), abs=1e-3)
        # Tipped 55 degrees forward about its base centre: the top comes down and out to the front.
        c, s = math.cos(math.radians(55)), math.sin(math.radians(55))
        assert (end.high[1], end.high[2]) == pytest.approx((c + 0.05 * s, s + 0.05 * c), abs=1e-3)

    def test_a_lever_tipped_into_its_mount_warns_and_reports_its_world_box(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        lever = {"id": "lever", "kind": "box", "size": [0.1, 1, 0.1], "colour": "#d06050"}
        lever |= {"against": "house", "side": "right", "keys": [{"t": 1, "roll": 40}]}
        clean["objects"].append(lever)

        report = StageProbe().probe(stage_of(tmp_path, clean))
        boxes = report.as_json()["boxes"]

        # Upright at the start; half rolled at the middle moment it already reaches into the house.
        ats = [f.at for f in report.findings if f.code == "overlap" and "lever" in f.message]
        assert ats == list(report.moments[1:])
        first, last = boxes[0]["objects"]["lever"], boxes[-1]["objects"]["lever"]
        # Centred 0.05 m off the house's face at x 1.2; rolled 40 degrees, its top swings inwards.
        c, s = math.cos(math.radians(40)), math.sin(math.radians(40))
        assert first[0] == pytest.approx(1.2, abs=1e-3)
        assert last[0] == pytest.approx(1.25 - s - 0.05 * c, abs=1e-3)
        assert [each["t"] for each in boxes] == list(report.moments)

    def test_the_page_names_only_solids_whose_triangles_cross(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # The ball's box overlaps the house's corner by 0.1 m, but the ball stays 0.07 m clear of
        # it; the beam goes 0.15 m into the house's side.
        ball = {"id": "ball", "kind": "sphere", "size": [1, 1, 1], "position": [1.6, 0, 1.6]}
        beam = {"id": "beam", "kind": "box", "size": [0.5, 0.5, 0.5], "position": [1.3, 0, -0.6]}
        clean["objects"] += [ball, beam]
        graphics = GraphicsRenderer()
        job = StageRenderer(graphics).job(stage_of(tmp_path, clean))

        [sample] = graphics.sample(job, (0.0,), probe=INSPECT)

        # Faces that only touch count too: the crate against the house, the lamp on the crate.
        assert sample.probe["crossing"] == [
            ["house", "crate"],
            ["house", "beam"],
            ["crate", "lamp"],
        ]

    def test_the_probe_warns_of_the_beam_in_the_house_and_not_of_the_ball_beside_it(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # At the house's front left corner, clear of the puppet card at its front right.
        ball = {"id": "ball", "kind": "sphere", "size": [1, 1, 1], "position": [-1.6, 0, 1.6]}
        beam = {"id": "beam", "kind": "box", "size": [0.5, 0.5, 0.5], "position": [1.3, 0, -0.6]}
        clean["objects"] += [ball, beam]

        report = StageProbe().probe(stage_of(tmp_path, clean))

        overlaps = [f.message for f in report.findings if f.code == "overlap"]
        assert overlaps == ["house and beam overlap by 0.15 m, 0.50 m high; their meshes cross"]
        assert ["beam", "house"] in report.as_json()["boxes"][0]["crossing"]

    def test_an_entrance_from_off_frame_warns_but_is_no_fault(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        puppet = clean["objects"][3]
        puppet["position"] = [-9, 0, 1.6]
        puppet["keys"] = [{"t": 0.5, "x": 1.2, "z": 1.6}]

        report = StageProbe().probe(stage_of(tmp_path, clean))

        assert report.faults == 0
        assert "puppet does not show at 0 s" in [f.message for f in report.findings]

    def test_a_turned_wall_is_measured_where_it_stands(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        # The wall runs from front left to back right along x + z = -1. The camera and the crate
        # stand in front of it, inside its axis-aligned box; the post stands on its line.
        clean["camera"].update(position=[2.4, 1.6, 1.2], target=[0, 0.9, -1])
        clean["objects"] = [
            {"id": "wall", "kind": "box", "size": [8, 2, 0.1], "colour": "#9fb48a",
             "position": [0, 0, -1], "rotate": [0, 45, 0]},
            {"id": "crate", "kind": "box", "size": [0.5, 0.5, 0.5], "colour": "#806040",
             "position": [0.4, 0, 0.2]},
            {"id": "post", "kind": "box", "size": [0.3, 0.6, 0.3], "colour": "#806040",
             "position": [1.5, 0, -2.5]},
        ]  # fmt: skip

        report = StageProbe().probe(stage_of(tmp_path, clean), [0.0])

        assert [
            (f.code, f.message.split(" overlap")[0])
            for f in report.findings
            if f.code in {"camera", "overlap"}
        ] == [("overlap", "wall and post")]

    def test_a_camera_looking_away_from_a_transparent_stage_draws_a_blank_frame(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        del clean["background"]
        clean["camera"]["target"] = [0, 30, 40]
        report = StageProbe().probe(stage_of(tmp_path, clean), [0.0])
        assert ("fault", "blank") in {(f.level, f.code) for f in report.findings}

    def test_the_command_exits_1_on_a_fault_and_prints_json(
        self, tmp_path: Path, clean: dict[str, Any]
    ) -> None:
        clean["camera"]["position"] = [0, 1, 0]
        out, err = io.StringIO(), io.StringIO()

        code = main(
            ["stage", "probe", str(save_stage(tmp_path, clean)), "--at", "0", "--json"], out, err
        )

        report = json.loads(out.getvalue())
        assert code == 1, err.getvalue()
        assert report["moments"] == [0.0]
        assert report["coverage"] == {"visibility": "sampled", "card_crossings": "sampled"}
        assert {
            "level": "fault",
            "code": "camera",
            "at": 0.0,
            "message": "the camera is inside house",
        } in report["findings"]
