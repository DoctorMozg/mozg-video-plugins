"""The multiplane camera: layer depths, camera tracks and their refusals, and parallax on screen."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.render import SceneRenderer
from animkit.scene import SceneReader
from animkit.scene_model import SceneError

INK = (45, 49, 66)
ORANGE = (239, 131, 84)
PAPER = (244, 239, 230)


def bar(x: int, y: int, height: int, fill: str) -> str:
    return f'<rect x="{x}" y="{y}" width="20" height="{height}" fill="{fill}"/>'


@pytest.fixture
def layered(pendulum: dict[str, Any]) -> dict[str, Any]:
    """Two flat layers, a near column at depth 1 and a far band at depth 4, and a camera pan."""
    pendulum["duration_s"] = 0.5
    pendulum["stepping"] = "ones"
    pendulum["parts"] = [
        {"id": "near", "depth": 1, "art": bar(100, 90, 90, "#2d3142")},
        {"id": "far", "depth": 4, "art": bar(200, 0, 60, "#ef8354")},
        {"id": "label", "art": '<rect width="10" height="10" fill="#2d3142"/>'},
    ]
    pan = [{"t": 0, "v": 0}, {"t": 0.25, "v": 80, "ease": "linear"}]
    pendulum["tracks"] = [{"part": "camera", "prop": "x", "keys": pan}]
    return pendulum


class TestDepthAndCameraTracks:
    def test_the_page_gets_each_depth_and_the_camera_at_rest(self, layered: dict[str, Any]) -> None:
        params = SceneReader().parse(layered).page_params()
        parts = params["parts"]
        assert isinstance(parts, list)
        assert [part["depth"] for part in parts] == [1.0, 4.0, None]
        assert params["camera"] == {
            "x": 0.0, "y": 0.0, "z": 0.0, "zoom": 1.0, "focus": 1.0, "aperture": 0.0, "shake": 0.0
        }  # fmt: skip

    def test_a_dolly_short_of_the_nearest_layer_is_taken(self, layered: dict[str, Any]) -> None:
        layered["tracks"].append({"part": "camera", "prop": "z", "keys": [{"t": 0, "v": 0.89}]})
        assert len(SceneReader().parse(layered).tracks) == 2

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"parts": [{"id": "camera"}]}, "id camera is kept for the camera's tracks"),
            (
                {"parts": [{"id": "a"}, {"id": "b", "parent": "a", "depth": 2}]},
                "only a part without a parent",
            ),
            ({"parts": [{"id": "a", "depth": 0}]}, "depth must be above 0"),
            (
                {"tracks": [{"part": "camera", "prop": "rotate", "keys": [{"t": 0, "v": 1}]}]},
                "prop must be one of x, y, z, zoom",
            ),
            (
                {"tracks": [{"part": "camera", "prop": "zoom", "keys": [{"t": 0, "v": 0}]}]},
                "zoom must be above 0",
            ),
            (
                {"tracks": [{"part": "camera", "prop": "aperture", "keys": [{"t": 0, "v": -1}]}]},
                "aperture must not be negative",
            ),
            (
                {"tracks": [{"part": "camera", "prop": "z", "keys": [{"t": 0, "v": 0.95}]}]},
                "camera.z reaches 0.95 at 0 s; it must stay below 0.9",
            ),
            ({"parts": [{"id": "a"}]}, "no part has a depth for it to move"),
        ],
        ids=["reserved", "child", "zero", "prop", "zoom", "aperture", "too close", "no layer"],
    )
    def test_a_bad_layer_or_camera_names_the_fault(
        self, layered: dict[str, Any], change: dict[str, Any], message: str
    ) -> None:
        layered.update(change)
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(layered)


def pixel(path: Path, frame: int, x: int, y: int) -> tuple[int, int, int]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{frame})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, timeout=60,
    ).stdout  # fmt: skip
    offset = (y * 320 + x) * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


def close(found: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= 12 for a, b in zip(found, wanted, strict=True))


@requires_tools
def test_a_pan_moves_the_near_layer_four_times_the_far_one(
    layered: dict[str, Any], tmp_path: Path
) -> None:
    take = tmp_path / "pan.mp4"
    SceneRenderer().render(SceneReader().parse(layered), take)
    assert close(pixel(take, 0, 110, 135), INK)
    assert close(pixel(take, 0, 210, 30), ORANGE)
    # After the pan of 80: the near column moved 80, the far band 20, the unlayered label none.
    assert close(pixel(take, 11, 30, 135), INK)
    assert close(pixel(take, 11, 110, 135), PAPER)
    assert close(pixel(take, 11, 190, 30), ORANGE)
    assert close(pixel(take, 11, 215, 30), PAPER)
    assert close(pixel(take, 11, 4, 4), INK)


class TestCameraMoves:
    def test_a_move_dollies_the_camera_with_a_wind_up(self, layered: dict[str, Any]) -> None:
        layered["tracks"] = []
        layered["actions"] = [
            {"do": "move", "part": "camera", "prop": "z", "from": 0, "to": 0.5, "start": 0.15,
             "end": 0.45, "anticipation": 0.2}
        ]  # fmt: skip
        dolly = SceneReader().parse(layered).tracks[0]
        assert (dolly.part, dolly.prop) == ("camera", "z")
        assert [round(float(key.v), 6) for key in dolly.keys] == [0.0, -0.1, 0.5]

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"prop": "rotate", "to": 1}, "prop must be one of x, y, z, zoom, focus, aperture"),
            (
                {"prop": "zoom", "to": 0},
                "camera.zoom that an action keys at 0.4 s: zoom must be above 0",
            ),
            ({"prop": "z", "to": 0.95}, "camera.z reaches 0.95"),
        ],
        ids=["prop", "zoom", "dolly"],
    )
    def test_a_bad_camera_move_names_the_fault(
        self, layered: dict[str, Any], fields: dict[str, object], message: str
    ) -> None:
        layered["tracks"] = []
        move = {"do": "move", "part": "camera", "from": 1, "start": 0, "end": 0.4, **fields}
        if fields["prop"] == "z":
            move["from"] = 0
        layered["actions"] = [move]
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(layered)
