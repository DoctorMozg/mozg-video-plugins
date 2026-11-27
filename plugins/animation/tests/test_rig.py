"""The rig check: pivots and joints on the art, mouth and eye sets, palette, and the command."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from animkit import app
from animkit.rig import RigChecker, markup_box
from animkit.scene import SceneReader

ARM = '<rect x="0" y="0" width="10" height="50" fill="#2d3142"/>'
OPEN = '<circle r="6" fill="#ffffff"/>'
SHUT = '<rect x="-6" width="12" height="2"/>'


@pytest.fixture
def puppet() -> dict[str, Any]:
    """A body with an arm hung at its shoulder and a face with a full mouth and blinking eyes."""
    mouths = {m: '<rect width="20" height="6" fill="#2d3142"/>' for m in "ABCDEFX"}
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1, "background": "#f4efe6",
        "parts": [
            {"id": "body", "pivot": [40, 100], "position": [160, 170],
             "art": '<path d="M0,0 h80 v100 h-80 Z" fill="#4f5d75"/>'},
            {"id": "arm", "parent": "body", "pivot": [5, 3], "position": [76, 20], "art": ARM},
            {"id": "mouth", "parent": "body", "position": [40, 60], "pivot": [10, 3],
             "swaps": mouths},
            {"id": "eyes", "parent": "body", "position": [40, 30],
             "swaps": {"open": OPEN, "closed": SHUT}},
        ],
    }  # fmt: skip


def lines(scene: dict[str, Any], palette: tuple[str, ...] = ()) -> list[str]:
    return [f.line() for f in RigChecker(palette).findings(SceneReader().parse(scene))]


class TestRig:
    def test_a_sound_rig_has_no_findings(self, puppet: dict[str, Any]) -> None:
        assert lines(puppet) == []

    def test_a_pivot_off_the_art_is_found(self, puppet: dict[str, Any]) -> None:
        puppet["parts"][1]["pivot"] = [5, 70]
        assert lines(puppet) == [
            "part arm: pivot (5, 70) lies outside its art, x 0 to 10, y 0 to 50"
        ]

    def test_a_joint_off_the_parent_is_found(self, puppet: dict[str, Any]) -> None:
        puppet["parts"][1]["position"] = [120, 20]
        assert lines(puppet) == [
            "part arm: hangs at (120, 20), off the art of its parent body, x 0 to 80, y 0 to 100"
        ]

    def test_relative_path_commands_are_measured(self, puppet: dict[str, Any]) -> None:
        puppet["parts"][0]["art"] = '<path d="m10,10 l30,0 c0,20 20,40 30,50 z" fill="#4f5d75"/>'
        puppet["parts"][0]["pivot"] = [40, 50]
        puppet["parts"][1]["position"] = [69, 59]
        assert lines(puppet) == []

    def test_incomplete_mouth_and_eye_sets_are_found(self, puppet: dict[str, Any]) -> None:
        del puppet["parts"][2]["swaps"]["E"]
        del puppet["parts"][3]["swaps"]["closed"]
        assert lines(puppet) == [
            "part mouth: its mouth set lacks E (A to F are needed)",
            "part eyes: has an open drawing but no closed one to blink with",
        ]

    def test_colours_outside_the_palette_are_found_once_per_part(
        self, puppet: dict[str, Any]
    ) -> None:
        found = lines(puppet, ("#2D3142", "#fff", "#4f5d75"))
        assert found == []
        assert lines(puppet, ("#2d3142", "#ffffff")) == [
            "part body: uses #4f5d75, not in the palette"
        ]


# An upper arm drawn from its shoulder at 0,0 out at 45 degrees, down and to the right: an A-pose.
A_POSE = '<path d="M-3,3 L37,43 L43,37 L3,-3 Z" fill="#2d3142"/>'


@pytest.fixture
def figure(puppet: dict[str, Any]) -> dict[str, Any]:
    """The puppet with its arm named as a character's left arm."""
    puppet["parts"][1]["id"] = "arm_l"
    return puppet


class TestRestPose:
    def test_a_hanging_arm_and_a_lone_lamp_arm_have_no_findings(
        self, figure: dict[str, Any]
    ) -> None:
        assert lines(figure) == []
        figure["parts"][1].update(id="arm", art=A_POSE, pivot=[0, 0])
        assert lines(figure) == []

    def test_an_a_pose_arm_is_found_with_the_turn_that_lowers_it(
        self, figure: dict[str, Any]
    ) -> None:
        figure["parts"][1].update(art=A_POSE, pivot=[0, 0])
        assert lines(figure) == [
            "part arm_l: rests 45 degrees from hanging, as an A-pose from a sheet does; lower it "
            'with "rotate": 45 (import --rest arm_l=45), and key gestures from there'
        ]
        figure["parts"][1]["rotate"] = 45
        assert lines(figure) == []

    def test_an_owners_prefix_counts_and_a_forearm_does_not(self, figure: dict[str, Any]) -> None:
        figure["parts"][1].update(art=A_POSE, pivot=[0, 0])
        figure["parts"][1]["id"] = "boss_arm_l"
        assert [line.split(",")[0] for line in lines(figure)] == [
            "part boss_arm_l: rests 45 degrees from hanging"
        ]
        figure["parts"][1]["id"] = "boss_fore_arm_l"
        assert lines(figure) == []

    def test_a_parents_turn_counts(self, figure: dict[str, Any]) -> None:
        figure["parts"][0]["rotate"] = -40
        assert [line.split(",")[0] for line in lines(figure)] == [
            "part arm_l: rests 40 degrees from hanging"
        ]

    def test_art_under_a_translate_is_measured_like_art_without_one(
        self, figure: dict[str, Any]
    ) -> None:
        figure["parts"][1].update(
            art='<g><path d="M0 0 L40 40" transform="translate(300,200)"/></g>', pivot=[300, 200]
        )
        assert [line.split(",")[0] for line in lines(figure)] == [
            "part arm_l: rests 45 degrees from hanging"
        ]

    def test_a_scaled_then_turned_path_is_mapped_in_order(self) -> None:
        art = '<path d="M0 0 L10 0" transform="translate(5,5) rotate(90) scale(2)"/>'
        assert markup_box(art) == pytest.approx((5, 5, 5, 25))

    def test_a_sleeve_stub_in_the_torso_is_found(self, figure: dict[str, Any]) -> None:
        figure["parts"][0]["art"] += '<rect x="80" y="15" width="30" height="15"/>'
        assert lines(figure) == [
            "part arm_l: the art of body reaches 34 px past this arm's shoulder at (76, 20), like "
            "a sleeve drawn into it; it shows once the arm is lowered, so clip body at the shoulder"
        ]


class TestSheetFidelity:
    def test_a_limb_far_larger_than_its_torso_is_found(self, figure: dict[str, Any]) -> None:
        # The torso box is 80x100; the arm sheet came back as one hanging limb of 2.5 times that.
        figure["parts"][1].update(art='<rect x="0" y="0" width="100" height="200"/>', pivot=[50, 0])
        assert lines(figure) == [
            "part arm_l: its art, x 0 to 100, y 0 to 200, is 2.5 times the area of body; a part "
            "sheet that holds more than its limb (a torso fragment, a distorted limb) draws like "
            "this, so redraw the sheet"
        ]

    def test_a_large_part_that_is_no_limb_is_left_alone(self, figure: dict[str, Any]) -> None:
        figure["parts"][1]["id"] = "hat"
        figure["parts"][1].update(art='<rect x="0" y="0" width="100" height="200"/>', pivot=[50, 0])
        assert lines(figure) == []


class TestCommand:
    def test_findings_are_listed_and_exit_one(self, puppet: dict[str, Any], tmp_path: Path) -> None:
        puppet["parts"][1]["pivot"] = [5, 70]
        path = tmp_path / "puppet.json"
        path.write_text(json.dumps(puppet))
        out = io.StringIO()
        assert app.main(["rig", "check", str(path)], out, io.StringIO()) == app.EXIT_FAILED
        assert out.getvalue().startswith("part arm: pivot (5, 70)")

    def test_a_sound_rig_says_so_and_exits_zero(
        self, puppet: dict[str, Any], tmp_path: Path
    ) -> None:
        path = tmp_path / "puppet.json"
        path.write_text(json.dumps(puppet))
        out = io.StringIO()
        argv = ["rig", "check", str(path), "--palette", "#2d3142,#4f5d75,#ffffff,#000000"]
        assert app.main(argv, out, io.StringIO()) == app.EXIT_OK
        assert out.getvalue() == f"{path}: the rig has no findings\n"
