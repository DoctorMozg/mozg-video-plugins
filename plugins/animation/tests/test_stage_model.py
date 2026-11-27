from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from animkit.app import main
from animkit.scene_model import SceneError
from animkit.stage_model import StageReader
from stage_builders import save_stage, stage_folder, write_card, write_glb

Change = Callable[[dict[str, Any]], object]


@pytest.fixture
def stage(tmp_path: Path) -> dict[str, Any]:
    return stage_folder(tmp_path)


def refused(folder: Path, stage: dict[str, Any], change: Change) -> str:
    change(stage)
    with pytest.raises(SceneError) as caught:
        StageReader().parse(stage, folder)
    return str(caught.value)


def obj(stage: dict[str, Any], ident: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in stage["objects"] if item["id"] == ident)
    return found


class TestAcceptedStage:
    def test_the_builder_stage_reads_with_every_kind_and_relation(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        read = StageReader().read(save_stage(tmp_path, stage))

        assert [item.kind for item in read.objects] == ["mesh", "box", "cylinder", "card"]
        crate, lamp, puppet = read.objects[1:]
        assert (crate.place.parent, crate.place.rests, crate.place.side) == (
            "house",
            "against",
            "left",
        )
        assert (lamp.place.parent, lamp.place.rests) == ("crate", "on")
        assert (puppet.place.parent, puppet.place.position, puppet.faces) == (
            None,
            (1.2, 0, 1),
            "camera",
        )
        assert read.objects[0].faces is None
        assert read.camera.target == "house"
        assert read.camera.keys[0].ease == "cubic-in-out"
        assert (read.environment.kind, read.environment.intensity) == ("room", 0.5)
        assert read.ground.colour is None
        assert read.encoding == "h264"

    def test_no_background_keeps_alpha(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        del stage["background"]
        assert StageReader().parse(stage, tmp_path).encoding == "prores4444"

    def test_a_card_from_frames_lists_its_pngs_in_order(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        (tmp_path / "walk").mkdir()
        for name in ("f0002.png", "f0001.png"):
            write_card(tmp_path / "walk" / name)
        card = obj(stage, "puppet")
        del card["image"]
        card["frames"] = "walk"

        read = StageReader().parse(stage, tmp_path)

        assert read.objects[3].frames == ("walk/f0001.png", "walk/f0002.png")

    def test_the_command_summarises_the_stage(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        out, err = io.StringIO(), io.StringIO()

        code = main(["stage", "check", str(save_stage(tmp_path, stage))], out, err)

        assert code == 0
        assert "look miniature; 1 mesh(es), 1 card(s), 2 primitive(s), 1 light(s)" in out.getvalue()
        assert "medium camera at 38 degrees with 1 key(s); renders as h264" in out.getvalue()

    def test_the_command_names_the_fault_and_fails(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        stage["look"] = "watercolour"
        out, err = io.StringIO(), io.StringIO()

        assert main(["stage", "check", str(save_stage(tmp_path, stage))], out, err) == 1
        assert "look must be one of miniature, realistic, toon" in err.getvalue()


class TestPlacement:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: obj(s, "lamp").update(parent="house"), "one of parent, on or against"),
            (
                lambda s: obj(s, "lamp").update(on="ghost"),
                "object lamp names parent ghost, which is not an object",
            ),
            (lambda s: obj(s, "lamp").update(on="lamp"), "objects form a loop: lamp > lamp"),
            (lambda s: obj(s, "lamp").update(on="puppet"), "a card is flat and holds none"),
            (lambda s: obj(s, "crate").pop("side"), "side must be one of left, right, back"),
            (lambda s: obj(s, "house").update(side="left"), "side goes with against"),
            (lambda s: obj(s, "house").update(position=[1, 0]), "position must be [x, y, z]"),
            (lambda s: obj(s, "lamp").update(position=[0, 600, 0]), "within 500 metres"),
            (lambda s: obj(s, "house").update(at=[0, 0]), "objects[0] has no field at"),
            (lambda s: obj(s, "puppet").update(faces="ghost"), "faces ghost, which is no object"),
            (lambda s: obj(s, "house").update(height=2400), "sizes are metres"),
            (lambda s: obj(s, "crate").update(size=[0.5, 0, 0.5]), "crate.size must be 0.005"),
            (lambda s: obj(s, "crate").update(colour="red"), "colour such as #f4efe6"),
            (lambda s: obj(s, "crate").update(file="x.glb"), "objects[1] has no field file"),
            (lambda s: obj(s, "lamp").update(id="crate"), "id crate is used twice"),
            (lambda s: obj(s, "lamp").update(id="Lamp 2"), "lower-case id"),
        ],
    )
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)

    def test_supports_that_go_round_are_refused(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        def loop(s: dict[str, Any]) -> None:
            del obj(s, "crate")["against"], obj(s, "crate")["side"]
            obj(s, "crate")["parent"] = "lamp"

        assert "objects form a loop: crate > lamp > crate" in refused(tmp_path, stage, loop)


class TestCameraAndLight:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: s["camera"].update(intent="hero"), "camera.intent must be one of"),
            (lambda s: s["camera"].update(fov_y=150), "camera.fov_y must be 8 to 120"),
            (lambda s: s["camera"].update(position=[0, -1, 6]), "above the ground (y > 0)"),
            (lambda s: s["camera"].update(target="ghost"), "'ghost' is no object of the stage"),
            (lambda s: s["camera"].update(roll=90), "camera.roll must be -45 to 45"),
            (lambda s: s["camera"]["keys"][0].update(t=2), "must rise after 0 and stay within 1"),
            (lambda s: s["camera"]["keys"].append({"t": 0.5, "fov_y": 30}), "keys[1].t must rise"),
            (lambda s: s["camera"]["keys"][0].pop("position"), "moves nothing"),
            (lambda s: s["camera"]["keys"][0].update(ease="bouncy"), "ease must be one of"),
            (lambda s: s["lights"][0].update(elevation=0), "elevation must be 2 to 90"),
            (lambda s: s["lights"][0].update(at=[0, 2, 0]), "lights[0] has no field at"),
            (lambda s: s["lights"][0].update(intensity=-1), "intensity must be 0 or more"),
            (lambda s: s["lights"][0].update(shadow="yes"), "shadow must be true or false"),
            (
                lambda s: s["lights"].append(
                    {"id": "lamp", "kind": "spot", "at": [0, 3, 0], "intensity": 5, "angle": 95}
                ),
                "lights[1].angle must be 1 to 89",
            ),
            (lambda s: s.update(background="environment"), "needs an hdri environment"),
            (lambda s: s.update(ground={"size": [20]}), "ground.size must be [width, depth]"),
            (lambda s: s.update(stage_version=1), "got 1; `animkit migrate FILE` rewrites it"),
            (lambda s: s.update(size=[321, 568]), "size must be [width, height], even"),
        ],
    )
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)

    def test_a_spot_aimed_at_an_object_reads(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        stage["lights"].append(
            {"id": "lamp", "kind": "spot", "at": [0, 3, 2], "target": "house", "intensity": 40}
        )
        read = StageReader().parse(stage, tmp_path)
        assert (read.lights[1].target, read.lights[1].angle, read.lights[1].shadow) == (
            "house",
            30.0,
            False,
        )


class TestMotion:
    def test_object_keys_and_card_playback_read(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        obj(stage, "puppet").update(
            faces=None, rotate=[0, 90, 0],
            keys=[{"t": 0.4, "x": 0.2, "y": 0.3, "z": 1, "ease": "linear"},
                  {"t": 1, "yaw": 0, "scale": 1.2, "opacity": 0}],
            play={"from": 0.2, "rate": 12, "mode": "once"},
        )  # fmt: skip
        obj(stage, "lamp")["keys"] = [{"t": 0.5, "x": 0.1}]

        read = StageReader().parse(stage, tmp_path)

        puppet = next(item for item in read.objects if item.id == "puppet")
        first, last = puppet.keys
        assert (first.x, first.y, first.z, first.ease, first.yaw) == (0.2, 0.3, 1, "linear", None)
        assert (last.yaw, last.scale, last.opacity, last.ease) == (0, 1.2, 0, "cubic-in-out")
        assert (puppet.faces, puppet.rotate) == (None, (0, 90, 0))
        assert puppet.play is not None
        assert (puppet.play.start, puppet.play.rate, puppet.play.mode) == (0.2, 12, "once")
        assert (read.objects[2].keys[0].x, read.objects[2].keys[0].z) == (0.1, None)
        assert read.objects[0].keys == ()
        assert read.objects[0].play is None

    def test_a_card_plays_one_drawing_a_frame_and_loops_by_default(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        obj(stage, "puppet")["play"] = {}
        play = StageReader().parse(stage, tmp_path).objects[3].play
        assert play is not None
        assert (play.start, play.rate, play.mode) == (0.0, None, "loop")

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: obj(s, "house").update(keys=[{"t": 2, "x": 1}]),
             "house.keys[0].t must rise after 0 and stay within 1"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "x": 0}, {"t": 0.5, "x": 1}]),
             "house.keys[1].t must rise"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5}]), "house.keys[0] moves nothing"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "at": [0, 1]}]),
             "house.keys[0] has no field at"),
            (lambda s: obj(s, "puppet").update(keys=[{"t": 0.5, "yaw": 30}]),
             "puppet.keys[0].yaw turns an object that faces camera every frame"),
            (lambda s: obj(s, "puppet").update(rotate=[0, 30, 0]),
             "puppet.rotate has a yaw of 30, but faces camera turns it every frame"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "opacity": 1.5}]),
             "house.keys[0].opacity must be 0 to 1"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "scale": 0}]),
             "house.keys[0].scale must be above 0 and at most 10"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "y": -501}]),
             "house.keys[0].y must be within 500 metres"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "x": 1, "spin": 1}]),
             "house.keys[0] has no field spin"),
            (lambda s: obj(s, "house").update(play={"mode": "loop"}),
             "house.play goes with a card"),
            (lambda s: obj(s, "puppet").update(play={"mode": "bounce"}),
             "puppet.play.mode must be one of loop, once, hold"),
            (lambda s: obj(s, "puppet").update(play={"rate": 0}),
             "puppet.play.rate must be above 0 and at most 60 drawings a second"),
            (lambda s: obj(s, "puppet").update(play={"from": 3}),
             "puppet.play.from must be 0 to 1"),
        ],
    )  # fmt: skip
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)


class TestTilt:
    def test_pitch_roll_and_pivot_read_static_and_keyed(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        obj(stage, "house").update(
            rotate=[10, 0, -5], pivot=[0.5, 0, 0.1],
            keys=[{"t": 0.3, "pitch": 55, "ease": "cubic-out"}, {"t": 0.6, "roll": 0}],
        )  # fmt: skip

        house = StageReader().parse(stage, tmp_path).objects[0]

        assert (house.rotate, house.pivot) == ((10, 0, -5), (0.5, 0, 0.1))
        assert [(key.pitch, key.roll) for key in house.keys] == [(55, None), (None, 0)]

    def test_an_object_stands_level_and_turns_about_its_base_centre_by_default(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        house = StageReader().parse(stage, tmp_path).objects[0]

        assert (house.rotate, house.pivot) == ((0, 0, 0), (0.5, 0, 0.5))

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: obj(s, "house").update(rotate=[100, 0, 0]),
             "house.rotate pitch must be -90 to 90 degrees"),
            (lambda s: obj(s, "house").update(rotate=[0, 0]),
             "house.rotate must be [pitch, yaw, roll]"),
            (lambda s: obj(s, "house").update(keys=[{"t": 0.5, "roll": -91}]),
             "house.keys[0].roll must be -90 to 90 degrees"),
            (lambda s: obj(s, "house").update(pivot=[0.5, 1.2, 0.5]),
             "house.pivot must be fractions of the box, 0 to 1"),
            (lambda s: obj(s, "house").update(pivot=[0.5, 0]), "house.pivot must be"),
        ],
    )  # fmt: skip
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)


class TestStartingScaleAndOpacity:
    def test_an_object_can_start_small_and_hidden_and_key_its_entrance(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        obj(stage, "house").update(scale=0.03, opacity=0, keys=[{"t": 1, "scale": 1, "opacity": 1}])

        house = StageReader().parse(stage, tmp_path).objects[0]

        assert (house.scale, house.opacity) == (0.03, 0)

    def test_an_object_starts_full_size_and_opaque_by_default(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        house = StageReader().parse(stage, tmp_path).objects[0]

        assert (house.scale, house.opacity) == (1, 1)

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: obj(s, "house").update(scale=0),
             "house.scale must be above 0 and at most 10"),
            (lambda s: obj(s, "house").update(opacity=1.2), "house.opacity must be 0 to 1"),
        ],
    )  # fmt: skip
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)


class TestFocus:
    def test_focus_reads_and_is_left_to_the_look_when_absent(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        assert StageReader().parse(stage, tmp_path).camera.focus is None
        stage["camera"]["focus"] = {"on": "puppet", "f_stop": 2, "tilt": 8}
        stage["camera"]["keys"][0]["focus"] = {"distance": 3.5}

        camera = StageReader().parse(stage, tmp_path).camera

        assert camera.focus is not None
        assert camera.focus != "off"
        assert (camera.focus.on, camera.focus.distance, camera.focus.f_stop) == ("puppet", None, 2)
        assert camera.focus.tilt == 8
        pull = camera.keys[0].focus
        assert pull is not None
        assert (pull.distance, pull.on, pull.f_stop) == (3.5, None, None)

    def test_false_turns_the_looks_focus_off(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        stage["camera"]["focus"] = False
        assert StageReader().parse(stage, tmp_path).camera.focus == "off"

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda s: s["camera"].update(focus={"on": "ghost"}),
             "camera.focus.on: 'ghost' is no object"),
            (lambda s: s["camera"].update(focus={"on": "house", "distance": 2}),
             "camera.focus takes one of on or distance"),
            (lambda s: s["camera"].update(focus={"distance": 0}),
             "camera.focus.distance must be 0.05"),
            (lambda s: s["camera"].update(focus={"f_stop": 0.2}),
             "camera.focus.f_stop must be 0.7 to 32"),
            (lambda s: s["camera"].update(focus={"tilt": 60}),
             "camera.focus.tilt must be -45 to 45"),
            (lambda s: s["camera"].update(focus=True), "camera.focus must be an object or false"),
            (lambda s: s["camera"]["keys"][0].update(focus={"tilt": 3}),
             "camera.keys[0].focus has no field tilt"),
            (lambda s: s["camera"]["keys"][0].update(focus={}),
             "camera.keys[0].focus moves nothing"),
        ],
    )  # fmt: skip
    def test_each_fault_is_refused_with_its_place(
        self, tmp_path: Path, stage: dict[str, Any], change: Change, message: str
    ) -> None:
        assert message in refused(tmp_path, stage, change)


class TestFiles:
    def test_an_escaping_path_is_refused(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        change: Change = lambda s: obj(s, "house").update(file="../house.glb")  # noqa: E731
        assert "must stay inside the stage's folder" in refused(tmp_path, stage, change)

    def test_a_stage_in_memory_without_a_folder_is_refused(self, stage: dict[str, Any]) -> None:
        with pytest.raises(SceneError, match="needs the stage's folder"):
            StageReader().parse(stage, None)

    @pytest.mark.parametrize(
        ("extra", "message"),
        [
            ({"extensionsRequired": ["KHR_draco_mesh_compression"]}, "requires KHR_draco_mesh"),
            ({"buffers": [{"byteLength": 168, "uri": "house.bin"}]}, "reads files outside itself"),
            ({"meshes": []}, "holds no mesh"),
        ],
    )
    def test_a_glb_the_loader_cannot_take_is_refused(
        self, tmp_path: Path, stage: dict[str, Any], extra: dict[str, Any], message: str
    ) -> None:
        write_glb(tmp_path / "house.glb", extra)
        assert message in refused(tmp_path, stage, lambda s: None)

    # TRELLIS.2 requires EXT_texture_webp on every GLB (fal-ai/trellis-2, 2026-11-22).
    @pytest.mark.parametrize("extension", ["KHR_mesh_quantization", "EXT_texture_webp"])
    def test_a_glb_needing_a_built_in_extension_is_accepted(
        self, tmp_path: Path, stage: dict[str, Any], extension: str
    ) -> None:
        write_glb(tmp_path / "house.glb", {"extensionsRequired": [extension]})
        assert StageReader().parse(stage, tmp_path).objects[0].file == "house.glb"

    def test_a_cut_short_glb_is_refused(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        path = tmp_path / "house.glb"
        path.write_bytes(path.read_bytes()[:-8])
        assert "cut short or damaged" in refused(tmp_path, stage, lambda s: None)

    def test_a_card_without_alpha_is_refused(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        write_card(tmp_path / "puppet.png", mode="L")
        assert "has no alpha (L); a card needs a cut-out PNG" in refused(
            tmp_path, stage, lambda s: None
        )

    def test_card_frames_of_two_sizes_are_refused(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        (tmp_path / "walk").mkdir()
        write_card(tmp_path / "walk" / "a.png")
        write_card(tmp_path / "walk" / "b.png", size=(40, 64))

        def frames(s: dict[str, Any]) -> None:
            del obj(s, "puppet")["image"]
            obj(s, "puppet")["frames"] = "walk"

        assert "differ in size" in refused(tmp_path, stage, frames)

    def test_a_card_with_image_and_frames_is_refused(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        change: Change = lambda s: obj(s, "puppet").update(frames="walk")  # noqa: E731
        assert "takes one of image (a PNG) or frames" in refused(tmp_path, stage, change)

    def test_an_hdri_environment_must_be_radiance(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        (tmp_path / "sky.hdr").write_bytes(b"not an hdr")
        change: Change = lambda s: s.update(environment={"kind": "hdri", "file": "sky.hdr"})  # noqa: E731
        assert "is not a Radiance .hdr file" in refused(tmp_path, stage, change)

    def test_an_hdri_environment_reads_and_may_show_as_background(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        (tmp_path / "sky.hdr").write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n")
        stage["environment"] = {"kind": "hdri", "file": "sky.hdr", "intensity": 0.8}
        stage["background"] = "environment"

        read = StageReader().parse(stage, tmp_path)

        assert (read.environment.file, read.background, read.encoding) == (
            "sky.hdr",
            "environment",
            "h264",
        )

    def test_an_hdri_keeps_full_intensity_by_default(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        (tmp_path / "sky.hdr").write_bytes(b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n")
        stage["environment"] = {"kind": "hdri", "file": "sky.hdr"}

        assert StageReader().parse(stage, tmp_path).environment.intensity == 1.0
