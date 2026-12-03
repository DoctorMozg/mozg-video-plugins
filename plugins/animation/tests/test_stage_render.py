"""The 3D stage page in a real Chrome: layout, determinism, alpha, HDRI light and card drawings."""

from __future__ import annotations

import io
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from anim_rig import requires_tools
from animkit.app import main
from animkit.graphics import GraphicsRenderer
from animkit.render import StageRenderer
from animkit.stage_model import Stage, StageReader
from PIL import Image
from stage_builders import save_stage, stage_folder, write_card

pytestmark = requires_tools

Box = tuple[float, float, float]

CENTRES = "JSON.stringify(Object.fromEntries(window.__stage3d.view.state.centres))"
POSES = (
    "JSON.stringify(Object.fromEntries([...window.__stage3d.view.state.holders].map(([id, h]) => "
    "[id, [h.position.x, h.position.y, h.position.z, h.scale.x, h.visible]])))"
)
DRAWING = (
    "(() => { const card = window.__stage3d.view.state.cards[0]; "
    "return card.textures.indexOf(card.material.map); })()"
)


def small(stage: dict[str, Any]) -> dict[str, Any]:
    stage["size"] = [160, 284]
    stage["camera"]["position"] = [3, 3.2, 12]
    stage["camera"]["keys"] = [{"t": 1, "position": [1, 2.4, 9]}]
    return stage


def read(folder: Path, stage: dict[str, Any]) -> Stage:
    return StageReader().read(save_stage(folder, stage))


def rgba(png: bytes | None, x: int, y: int) -> tuple[int, int, int, int]:
    assert png is not None
    picture = Image.open(io.BytesIO(png)).convert("RGBA")
    at = 4 * (y * picture.width + x)
    red, green, blue, alpha = picture.tobytes()[at : at + 4]
    return red, green, blue, alpha


def decoded(path: Path, size: tuple[int, int]) -> np.ndarray:
    """Every frame of a take as one (frames, height, width, 3) array."""
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, timeout=60,
    )  # fmt: skip
    width, height = size
    return np.frombuffer(done.stdout, np.uint8).reshape(-1, height, width, 3).astype(np.int16)


@pytest.fixture
def stage(tmp_path: Path) -> dict[str, Any]:
    return small(stage_folder(tmp_path))


@pytest.fixture
def graphics() -> GraphicsRenderer:
    return GraphicsRenderer()


class TestStagePage:
    def test_relations_place_objects_from_their_loaded_boxes(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        centres = json.loads(str(graphics.sample(job, [0.0], probe=CENTRES)[0].probe))

        assert centres["house"] == pytest.approx([0, 1.2, 0], abs=1e-6)
        assert centres["crate"] == pytest.approx([-1.45, 0.25, 0], abs=1e-6)
        assert centres["lamp"] == pytest.approx([-1.45, 0.7, 0], abs=1e-6)

    # Realistic draws its default depth of field, which keeps no state between frames either.
    @pytest.mark.parametrize("look", ["miniature", "realistic"])
    def test_a_take_is_drawn_and_two_software_renders_differ_at_most_in_edge_pixels(
        self, tmp_path: Path, stage: dict[str, Any], monkeypatch: pytest.MonkeyPatch, look: str
    ) -> None:
        # Under load SwiftShader's MSAA gives a few card-edge pixels one of two values; x264 spreads
        # that faintly, worst of 40 pairs 166 px over 8 levels and 2 over 24 (a 2 cm move: 129).
        monkeypatch.setenv("FFKIT_GL", "software")
        stage["look"] = look
        graphics = GraphicsRenderer()
        renderer = StageRenderer(graphics)
        scene = read(tmp_path, stage)

        first = renderer.render(scene, tmp_path / "a.mp4")
        renderer.render(scene, tmp_path / "b.mp4")

        a, b = (decoded(tmp_path / name, scene.size) for name in ("a.mp4", "b.mp4"))
        assert first.frames == len(a) == len(b) == 24
        apart = np.abs(a - b).max(axis=3)
        assert (apart > 24).sum(axis=(1, 2)).max() <= 20
        assert (apart > 8).mean(axis=(1, 2)).max() <= 0.01
        assert np.abs(a[0] - a[-1]).max() > 24
        assert first.gl == graphics.backend().renderer

    def test_no_background_and_a_shadow_ground_leave_the_sky_transparent(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        del stage["background"]
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        png = graphics.sample(job, [0.0])[0].png

        assert job.encoding == "prores4444"
        assert rgba(png, 2, 2)[3] == 0
        assert rgba(png, 80, 160)[3] == 255

    def test_an_hdri_lights_the_stage_and_shows_as_its_background(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        # Two flat pixels of a Radiance file: a warm sky the stage takes its light from.
        header = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 2\n"
        (tmp_path / "sky.hdr").write_bytes(header + bytes([200, 120, 40, 129]) * 2)
        stage["environment"] = {"kind": "hdri", "file": "sky.hdr"}
        stage["background"] = "environment"
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        red, green, blue, alpha = rgba(graphics.sample(job, [0.0])[0].png, 2, 2)

        assert alpha == 255
        assert red > green > blue

    def test_card_frames_change_drawing_every_frame(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        walk = tmp_path / "walk"
        walk.mkdir()
        for name, colour in (("a.png", (220, 40, 40, 255)), ("b.png", (40, 40, 220, 255))):
            Image.new("RGBA", (32, 64), colour).save(walk / name)
        card = next(item for item in stage["objects"] if item["id"] == "puppet")
        del card["image"]
        card.update(frames="walk", position=[0, 0, 3])
        stage["camera"] = {"intent": "close", "fov_y": 30, "position": [0, 0.55, 6],
                           "target": "puppet"}  # fmt: skip
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        shots = graphics.sample(job, [0.0, 1 / 24])

        first = rgba(shots[0].png, 80, 142)
        second = rgba(shots[1].png, 80, 142)
        assert first[0] > first[2]
        assert second[2] > second[0]


MATERIALS = (
    "JSON.stringify((() => { const found = {}; window.__stage3d.view.state.holders.forEach("
    "(holder, id) => holder.traverse((node) => { if (!node.isMesh) return; if (node.name === "
    "'outline') { found[id].push('outlined'); return; } found[id] = [node.material.type, "
    "Boolean(node.geometry.attributes.normal)]; })); return found; })())"
)


class TestMotion:
    def poses(
        self, graphics: GraphicsRenderer, folder: Path, stage: dict[str, Any], times: list[float]
    ) -> list[dict[str, list[Any]]]:
        job = StageRenderer(graphics).job(read(folder, stage))
        return [json.loads(str(shot.probe)) for shot in graphics.sample(job, times, probe=POSES)]

    def test_a_keyed_card_eases_through_its_keys_whatever_the_seek_order(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        puppet = stage["objects"][3]
        puppet["position"] = [-2, 0, 1]
        puppet["keys"] = [{"t": 0.5, "x": 0, "z": 1, "ease": "linear"},
                          {"t": 1, "y": 0.4, "scale": 1.5, "ease": "linear"}]  # fmt: skip

        late, start, half, quarter, again = self.poses(
            graphics, tmp_path, stage, [1.0, 0.0, 0.5, 0.25, 1.0]
        )

        assert [start["puppet"][0], quarter["puppet"][0], half["puppet"][0]] == pytest.approx(
            [-2, -1, 0], abs=1e-6
        )
        assert late["puppet"][1:4] == pytest.approx([0.4, 1, 1.5], abs=1e-6)
        assert again == late

    def test_what_rests_on_a_moving_support_goes_with_it(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        stage["objects"][1]["keys"] = [{"t": 1, "z": 0.8}]

        start, end = self.poses(graphics, tmp_path, stage, [0.0, 1.0])

        assert end["crate"][2] - start["crate"][2] == pytest.approx(0.8, abs=1e-6)
        assert end["lamp"][:3] == pytest.approx(
            [end["crate"][0], start["lamp"][1], end["crate"][2]], abs=1e-6
        )

    def test_an_object_fades_and_hides_at_opacity_zero(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        stage["objects"][3]["keys"] = [{"t": 1, "opacity": 0, "ease": "linear"}]
        faded = (
            "(() => { const holder = window.__stage3d.view.state.holders.get('puppet'); "
            "let mesh = null; "
            "holder.traverse((node) => { if (!mesh && node.isMesh) mesh = node; }); "
            "return [mesh.material.opacity, holder.visible]; })()"
        )
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        half, gone = (shot.probe for shot in graphics.sample(job, [0.5, 1.0], probe=faded))

        assert half == [pytest.approx(0.5), True]
        assert gone == [0, False]

    def test_a_card_walk_cycle_starts_and_stops_with_its_playback(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        (tmp_path / "walk").mkdir()
        for index in range(3):
            write_card(tmp_path / "walk" / f"w{index}.png")
        puppet = stage["objects"][3]
        del puppet["image"]
        puppet.update(frames="walk", play={"from": 0.5, "rate": 12, "mode": "once"})
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        shots = graphics.sample(job, [0.0, 0.5, 0.6, 1.0], probe=DRAWING)

        assert [shot.probe for shot in shots] == [0, 0, 1, 2]


# x, z and lift of 0.3 by 0.6 m boxes 2, 4 and 10 m from a lens at z 6, 0.5 m up, at 30 degrees,
# on a landscape frame so each stands apart on screen.
ROW = {"near": (-0.45, 4.0, 0.0), "mid": (0.0, 2.0, 0.0), "far": (1.2, -4.0, 0.0)}
# One box at the focus distance high in the frame, and one nearer in the rows of the focus.
BAND = {"mid": (0.0, 2.0, 0.0), "high": (0.45, 2.0, 0.8), "near": (-0.45, 4.0, 0.0)}


def focus_stage(
    stage: dict[str, Any], focus: object, boxes: dict[str, Box] = ROW, scale: float = 1.0
) -> dict[str, Any]:
    """A uniform scale leaves the picture alone and shortens every distance to the lens."""
    stage.update(look="realistic", size=[320, 180])
    stage["camera"] = {
        "intent": "medium",
        "fov_y": 30,
        "position": [0, 0.5 * scale, 6 * scale],
        "target": [0, 0.5 * scale, 2 * scale],
        "focus": focus,
    }
    stage["objects"] = [
        {
            "id": name,
            "kind": "box",
            "size": [0.3 * scale, 0.6 * scale, 0.3 * scale],
            "colour": "#d8c040",
            "position": [x * scale, lift * scale, z * scale],
        }
        for name, (x, z, lift) in boxes.items()
    ]
    return stage


def edge_energy(png: bytes | None, box: Box, rows: tuple[float, float] = (0.0, 0.6)) -> float:
    """Squared luminance gradients in the box's screen rectangle between two heights on it,
    widened by 4 px."""
    assert png is not None
    grey = np.asarray(Image.open(io.BytesIO(png)).convert("L"), np.float64)
    height, width = grey.shape
    x, z, lift = box
    scale = (height / 2) / np.tan(np.radians(15)) / (6 - z)
    left, right = width / 2 + (x - 0.15) * scale, width / 2 + (x + 0.15) * scale
    top = height / 2 - (lift + rows[1] - 0.5) * scale
    bottom = height / 2 + (0.5 - lift - rows[0]) * scale
    area = grey[int(top) - 4 : int(bottom) + 4, int(left) - 4 : int(right) + 4]
    return float((np.diff(area, axis=0) ** 2).sum() + (np.diff(area, axis=1) ** 2).sum())


class TestFocus:
    def shot(self, folder: Path, graphics: GraphicsRenderer, stage: dict[str, Any]) -> bytes | None:
        return graphics.sample(StageRenderer(graphics).job(read(folder, stage)), [0.0])[0].png

    def test_the_focused_box_stays_sharp_and_the_others_blur(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        sharp = self.shot(tmp_path, graphics, focus_stage(stage, False))
        soft = self.shot(tmp_path, graphics, focus_stage(stage, {"on": "mid", "f_stop": 1.4}))

        kept = {name: edge_energy(soft, box) / edge_energy(sharp, box) for name, box in ROW.items()}

        assert kept["mid"] > 0.85
        assert kept["near"] < 0.6
        assert kept["far"] < 0.75

    def test_a_key_pulls_focus_from_one_box_to_another(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        focus_stage(stage, {"on": "mid", "f_stop": 1.4})
        stage["camera"]["keys"] = [{"t": 1, "focus": {"on": "near"}}]
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        start, end = (shot.png for shot in graphics.sample(job, [0.0, 1.0]))

        assert edge_energy(start, ROW["mid"]) > 1.5 * edge_energy(end, ROW["mid"])
        assert edge_energy(end, ROW["near"]) > 1.5 * edge_energy(start, ROW["near"])

    def test_a_blurred_card_spreads_its_figure_not_its_rectangle(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        # The card stands 3 m away as in the AO test, with focus 8 m behind it at f/1.4.
        card = stage["objects"][3]
        card.update(position=[0, 0, 0], faces=None)
        stage.update(look="realistic", objects=[card])
        stage["camera"] = {
            "intent": "medium",
            "fov_y": 30,
            "position": [0, 0.55, 3],
            "target": [0, 0.55, 0],
            "focus": {"distance": 11, "f_stop": 1.4},
        }
        with_card = self.shot(tmp_path, graphics, stage)
        card["position"] = [0, 0, 20]
        without = self.shot(tmp_path, graphics, stage)

        corner, bare = rgba(with_card, 36, 50), rgba(without, 36, 50)
        inside = rgba(with_card, 80, 142)
        assert inside[0] > inside[2] + 40
        assert max(abs(a - b) for a, b in zip(corner, bare, strict=True)) <= 3

    def test_the_miniature_plane_blurs_what_stands_off_it_not_what_shares_its_rows(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        energy = {}
        for name, focus in (("off", False), ("default", None), ("flat", {"f_stop": 1, "tilt": 0})):
            focus_stage(stage, focus, BAND, scale=0.25)
            stage["look"] = "miniature"
            if focus is None:
                del stage["camera"]["focus"]
            png = self.shot(tmp_path, graphics, stage)
            energy[name] = {box: edge_energy(png, BAND[box]) for box in BAND}
            # The target is level with the lens, at the top of the mid box: the band runs there.
            energy[name]["band"] = edge_energy(png, BAND["mid"], (0.4, 0.6))
            energy[name]["foot"] = edge_energy(png, BAND["mid"], (0.0, 0.2))

        kept = {box: energy["default"][box] / energy["off"][box] for box in energy["off"]}
        # Measured 0.86 and 0.35 (2026-11-22): the steep plane leaves only the band's rows sharp.
        assert kept["band"] > 0.75
        assert kept["foot"] < kept["band"] - 0.3
        assert kept["near"] < 0.6
        assert kept["high"] < 0.75
        # Untilted, the high box stands in the plane of focus: the tilt is what blurs it.
        assert energy["flat"]["high"] / energy["off"]["high"] > 0.85

    def test_realistic_and_miniature_focus_by_default_and_false_turns_it_off(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        has_dof = "window.__stage3d.view.state.chain.dof !== null"
        found = []
        cases = (
            ("realistic", None),
            ("realistic", False),
            ("miniature", None),
            ("toon", None),
            ("toon", {"f_stop": 2}),
        )
        for look, focus in cases:
            stage["look"] = look
            stage["camera"].pop("focus", None)
            if focus is not None:
                stage["camera"]["focus"] = focus
            job = StageRenderer(graphics).job(read(tmp_path, stage))
            found.append(graphics.sample(job, [0.0], probe=has_dof)[0].probe)

        assert found == [True, False, True, False, True]


class TestLooks:
    @pytest.mark.parametrize("look", ["miniature", "realistic", "toon"])
    def test_each_look_draws_a_frame_the_same_after_other_frames(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer, look: str
    ) -> None:
        stage["look"] = look
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        first, _, again = graphics.sample(job, [0.5, 0.0, 0.5])

        assert first.png == again.png

    @pytest.mark.parametrize("look", ["miniature", "realistic", "toon"])
    def test_a_colour_background_lands_exact_through_any_tone_map(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer, look: str
    ) -> None:
        stage["look"] = look
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        assert rgba(graphics.sample(job, [0.0])[0].png, 2, 2) == (244, 239, 230, 255)

    def test_toon_swaps_in_toon_materials_and_outlines_all_but_cards(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        stage["look"] = "toon"
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        found = json.loads(str(graphics.sample(job, [0.0], probe=MATERIALS)[0].probe))

        assert found == {
            "house": ["MeshToonMaterial", True, "outlined"],
            "crate": ["MeshToonMaterial", True, "outlined"],
            "lamp": ["MeshToonMaterial", True, "outlined"],
            "puppet": ["MeshToonMaterial", True],
        }

    def test_a_toon_outline_is_capped_by_the_objects_own_smallest_side(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        # A 0.025 m line swamped 9 cm cups; a wall turned 45 degrees is measured before its turn.
        stage["look"] = "toon"
        stage["objects"] = [
            {"id": "house", "kind": "box", "size": [2.4, 2.4, 2.4], "position": [0, 0, 0]},
            {"id": "cup", "kind": "cylinder", "size": [0.09, 0.08, 0.09],
             "position": [1.6, 0, 1.0]},
            {"id": "wall", "kind": "box", "size": [3, 2, 0.05], "position": [0, 0, -3],
             "rotate": [0, 45, 0]},
        ]  # fmt: skip
        widths = (
            "JSON.stringify(Object.fromEntries([...window.__stage3d.view.state.holders].map("
            "([id, holder]) => [id, holder.getObjectByName('outline').userData.width])))"
        )
        job = StageRenderer(graphics).job(read(tmp_path, stage))

        found = json.loads(str(graphics.sample(job, [0.0], probe=widths)[0].probe))

        assert found == pytest.approx({"house": 0.025, "cup": 0.08 * 0.08, "wall": 0.08 * 0.05})

    def test_a_card_shows_its_silhouette_not_its_rectangle_in_the_ao_pass(
        self, tmp_path: Path, stage: dict[str, Any], graphics: GraphicsRenderer
    ) -> None:
        # Straight on at 3 m with a 30 degree lens, the 0.55 x 1.1 m card spans x 32..128 and
        # y 45..239 of 160x284, 0.3 m before a wall. A card drawn whole into GTAO's normal pass
        # put an occlusion halo along the rectangle: up to 21 levels left of it, 10 above it.
        stage["look"] = "miniature"
        # Measured under a full room; at the 0.5 default the silhouette's own soft occlusion
        # spreads into the patches below.
        stage["environment"] = {"kind": "room", "intensity": 1.0}
        wall = {"id": "wall", "kind": "box", "size": [3, 2, 0.1], "colour": "#c8bca8",
                "position": [0, 0, -0.35]}  # fmt: skip
        stage["objects"] = [stage["objects"][3], wall]
        stage["objects"][0].update(position=[0, 0, 0], faces=None)
        stage["camera"] = {"intent": "medium", "fov_y": 30, "position": [0, 0.55, 3],
                           "target": [0, 0.55, 0]}  # fmt: skip
        with_card = graphics.sample(StageRenderer(graphics).job(read(tmp_path, stage)), [0.0])
        stage["objects"][0]["position"] = [0, 0, 20]
        without = graphics.sample(StageRenderer(graphics).job(read(tmp_path, stage)), [0.0])

        inside = rgba(with_card[0].png, 80, 142)
        assert inside[0] > inside[2] + 40
        card, bare = (
            np.asarray(Image.open(io.BytesIO(shot[0].png or b"")).convert("RGB"), np.int16)
            for shot in (with_card, without)
        )
        apart = np.abs(card - bare).max(axis=2)
        assert apart[54:64, 26:30].max() <= 5, "a halo left of the card's rectangle"
        assert apart[39:43, 35:48].max() <= 5, "a halo above the card's rectangle"

    def test_the_command_renders_a_new_take_and_names_the_gl(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        out, err = io.StringIO(), io.StringIO()
        take = tmp_path / "take.mp4"

        code = main(
            ["stage", "render", str(save_stage(tmp_path, stage)), "--out", str(take)], out, err
        )

        assert code == 0, err.getvalue()
        assert take.is_file()
        assert "24 frames, 1 s, WebGL on " in out.getvalue()
        assert re.search(r"; drawn in \d+\.\d s at \d+\.\d fps\n$", out.getvalue())
        receipt = json.loads(take.with_suffix(".mp4.receipt.json").read_text())
        assert set(receipt["assets"]) == {"house.glb", "puppet.png"}
        assert receipt["frames"] == 24
        assert receipt["fps"] == "24"
