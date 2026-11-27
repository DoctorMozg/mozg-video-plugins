"""Mask panes: white pixels counted and boxed, and the subtree and pivot panes of a real render."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.errors import AnimError
from animkit.masks import MaskFrame, MaskRender, Pane
from animkit.scene import SceneReader
from PIL import Image


def pane(rows: list[str]) -> bytes:
    return b"".join(bytes(255 if c == "#" else 0 for c in row) for row in rows)


class TestMaskFrame:
    def test_white_pixels_are_counted_and_boxed(self) -> None:
        frame = MaskFrame(5, 4, (pane([".....", "..##.", ".#...", "....."]), pane(["....."] * 4)))
        assert frame.count(0) == 3
        assert frame.box(0) == (1, 1, 4, 3)
        assert frame.count(1) == 0
        assert frame.box(1) is None

    def test_the_farthest_white_pixel_is_found(self) -> None:
        arm = pane(["#....", "##...", ".##..", "..#.."])
        frame = MaskFrame(5, 4, (arm, pane(["....."] * 4)))
        assert frame.farthest(0, 0, 0) == (2, 3)
        assert frame.farthest(1, 0, 0) is None


@pytest.fixture
def body() -> dict[str, Any]:
    """A body that slides right, with an arm hung at its shoulder and a lamp apart."""
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 0.5,
        "background": "#f4efe6",
        "parts": [
            {"id": "body", "position": [40, 40], "art": "<rect width='40' height='80'/>"},
            {"id": "arm_l", "parent": "body", "position": [40, 10], "pivot": [5, 0],
             "art": "<rect width='10' height='50'/>"},
            {"id": "lamp", "position": [260, 20], "art": "<circle r='10'/>"},
        ],
        "tracks": [
            {"part": "body", "prop": "x", "keys": [{"t": 0, "v": 40}, {"t": 0.5, "v": 140}]}
        ],
    }  # fmt: skip


class TestPanes:
    def test_a_step_out_of_range_is_refused(self, body: dict[str, Any]) -> None:
        with pytest.raises(AnimError, match="the step is"):
            MaskRender().read(SceneReader().parse(body), [Pane("body")], 5.0, lambda f: f.count(0))

    @requires_tools
    def test_a_subtree_holds_the_children_and_a_pivot_dot_marks_the_joint(
        self, body: dict[str, Any]
    ) -> None:
        panes = [Pane("body", solo=True), Pane("body", solo=True, subtree=True),
                 Pane("arm_l", solo=True, pivot=3)]  # fmt: skip
        step, boxes = MaskRender().read(
            SceneReader().parse(body), panes, 0.25, lambda f: [f.box(i) for i in range(3)]
        )

        assert step == 0.25
        assert len(boxes) == 2
        alone, whole, dot = boxes[0]
        assert alone == (40, 40, 80, 120)
        assert whole == (40, 40, 85, 120)
        assert dot is not None
        assert (dot[0] + dot[2]) / 2 == pytest.approx(80, abs=1)
        assert (dot[1] + dot[3]) / 2 == pytest.approx(50, abs=1)
        later = boxes[1][1]
        assert later is not None
        assert later[0] == pytest.approx(90, abs=1)

    @requires_tools
    def test_a_clip_path_holds_in_every_pane(self, body: dict[str, Any]) -> None:
        # Each pane defines the clip again; without its own ids the second would find the first's.
        body["parts"][2]["art"] = (
            "<defs><clipPath id='round'><circle r='10'/></clipPath></defs>"
            "<rect x='-20' y='-20' width='40' height='40' clip-path='url(#round)'/>"
        )
        panes = [Pane("body", solo=True), Pane("lamp", solo=True)]
        _, boxes = MaskRender().read(SceneReader().parse(body), panes, 0.5, lambda f: f.box(1))
        assert boxes[0] == (250, 10, 270, 30)


@pytest.fixture
def reach() -> dict[str, Any]:
    """A torso with the arm tucked behind it and the forearm, turned, lying across the chest."""
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 0.5,
        "parts": [
            {"id": "torso", "position": [40, 40], "art": "<rect width='60' height='100'/>"},
            {"id": "arm", "parent": "torso", "z": -1, "position": [20, 10], "pivot": [5, 0],
             "rotate": 10, "art": "<rect width='10' height='40'/>"},
            {"id": "forearm", "parent": "arm", "position": [5, 40], "pivot": [5, 0], "rotate": -60,
             "art": "<rect width='10' height='30'/>"},
        ],
        "tracks": [],
    }  # fmt: skip


@requires_tools
class TestDrawIn:
    def read(self, scene: dict[str, Any]) -> tuple[int, tuple[int, int, int, int] | None]:
        panes = [Pane("forearm"), Pane("forearm", solo=True)]
        _, found = MaskRender().read(
            SceneReader().parse(scene), panes, 0.5, lambda f: (f.count(0), f.box(1))
        )
        shown: tuple[int, tuple[int, int, int, int] | None] = found[0]
        return shown

    def test_a_forearm_drawn_in_the_torso_crosses_it_where_it_stood(
        self, reach: dict[str, Any]
    ) -> None:
        hidden, nested = self.read(reach)
        reach["parts"][2].update(draw_in="torso", z=1)
        shown, moved = self.read(reach)

        assert hidden == 0
        assert shown > 250
        assert nested is not None
        assert moved == nested


@requires_tools
def test_a_painted_layer_is_masked_by_its_own_alpha(tmp_path: Path) -> None:
    # A 40x30 picture whose left half is clear: only the opaque half counts as the part.
    picture = Image.new("RGBA", (40, 30), (0, 0, 0, 0))
    picture.paste((200, 80, 40, 255), (20, 0, 40, 30))
    picture.save(tmp_path / "half.png")
    scene = {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 0.25,
        "background": "#f4efe6",
        "parts": [{"id": "half", "image": "half.png", "position": [100, 50]}],
    }  # fmt: skip
    (tmp_path / "scene.json").write_text(json.dumps(scene), encoding="utf-8")

    _, boxes = MaskRender().read(
        SceneReader().read(tmp_path / "scene.json"), [Pane("half", solo=True)], 0.25,
        lambda f: f.box(0),
    )  # fmt: skip

    assert boxes[0] == (120, 50, 140, 80)
