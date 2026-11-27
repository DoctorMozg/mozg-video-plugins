"""How much of each part shows: findings from measured steps, the acting clock, a real render."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit import app
from animkit.scene import SceneReader
from animkit.visibility import ActingClock, PartVisibility, Sample, VisibilityMeter, drawn_parts

STEP = 0.1


def measured(*shares: float | None, acting: bool = True) -> PartVisibility:
    """Steps of 0.1 s with 100 pixels drawn and the given share showing; None is not drawn."""
    samples = tuple(
        Sample(i * STEP, 0 if share is None else 100, round((share or 0) * 100), acting)
        for i, share in enumerate(shares)
    )
    return PartVisibility("doc", STEP, samples)


class TestGroupPart:
    def test_a_group_with_showing_children_is_no_dead_weight(self) -> None:
        group = tuple(Sample(i * STEP, 0, 0, True, (400, 380)) for i in range(4))
        found = PartVisibility("grp", STEP, group)
        assert found.findings() == []
        assert found.summary() == "grp: 95% visible on average, 95% at least, drawn on 4 of 4 steps"

    def test_a_group_whose_children_never_draw_is_still_reported(self) -> None:
        empty = tuple(Sample(i * STEP, 0, 0, True, (0, 0)) for i in range(4))
        assert PartVisibility("grp", STEP, empty).findings() == [
            "grp: never drawn in frame; remove it or give it a time on screen"
        ]


class TestFindings:
    def test_a_part_in_full_view_has_none(self) -> None:
        assert measured(1.0, 1.0, 0.9, 1.0).findings() == []

    def test_a_hidden_part_that_does_not_act_has_none(self) -> None:
        assert measured(1.0, 0.0, 0.0, 0.0, 0.0, 1.0, acting=False).findings() == []

    def test_acting_hidden_across_a_short_glimpse_is_one_stretch(self) -> None:
        found = measured(1.0, 0.1, 0.1, 0.5, 0.1, 0.1, 1.0, 1.0, 1.0).findings()
        assert found == ["doc: moves while under 30% visible from 0.10 to 0.60 s (at worst 10%)"]

    def test_a_hide_no_longer_than_a_glimpse_is_not_listed(self) -> None:
        assert measured(1.0, 0.1, 0.1, 0.1, 1.0, 1.0).findings() == []

    def test_two_short_glimpses_flicker_and_one_long_showing_does_not(self) -> None:
        flicker = measured(0.0, 0.2, 0.0, 0.0, 0.2, 0.0, 0.0, acting=False).findings()
        assert flicker == [
            "doc: flickers, showing in 2 glimpses shorter than 0.3 s (at 0.10, 0.40 s)"
        ]
        steady = measured(0.0, 0.2, 0.2, 0.2, 0.2, 0.0, acting=False).findings()
        assert steady == []

    def test_a_glimpse_between_steps_where_the_part_is_not_drawn_is_a_blink(self) -> None:
        assert measured(None, 0.0, 1.0, None, None, 1.0, None, acting=False).findings() == []

    def test_a_part_hidden_while_its_children_show_does_not_act_hidden(self) -> None:
        tucked = tuple(Sample(i * STEP, 100, 5, True, (300, 150)) for i in range(4))
        assert PartVisibility("arm", STEP, tucked).findings() == []
        buried = tuple(Sample(i * STEP, 100, 5, True, (300, 30)) for i in range(4))
        assert PartVisibility("arm", STEP, buried).findings() == [
            "arm: moves while under 30% visible from 0.00 to 0.40 s (at worst 10%)"
        ]

    def test_a_part_that_never_shows_is_dead_weight(self) -> None:
        assert measured(0.0, 0.01, 0.0).findings() == [
            "doc: never shows, at most 1% visible; it is dead weight"
        ]

    def test_a_part_never_in_frame_says_so(self) -> None:
        part = measured(None, None)
        assert part.findings() == [
            "doc: never drawn in frame; remove it or give it a time on screen"
        ]
        assert part.summary() == "doc: not drawn in frame on any of 2 steps"


@pytest.fixture
def racks() -> dict[str, Any]:
    """A document sliding behind racks with 6 px gaps, a lamp in front and a safe walled in."""
    racks = "".join(
        f"<rect x='{x}' y='40' width='{w}' height='100' fill='#333'/>"
        for x, w in ((0, 60), (66, 60), (132, 60), (198, 122))
    )
    return {
        "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1.5,
        "stepping": "ones", "background": "#f4efe6",
        "parts": [
            {"id": "frame", "position": [0, 0]},
            {"id": "doc", "parent": "frame", "z": 0,
             "art": "<rect y='60' width='16' height='30' fill='#ffffff'/>"},
            {"id": "racks", "z": 1, "art": racks},
            {"id": "safe", "z": 0, "art": "<rect x='250' y='60' width='30' height='30'/>"},
            {"id": "lamp", "z": 2, "art": "<circle cx='160' cy='20' r='12' fill='#fc0'/>"},
        ],
        "tracks": [
            {"part": "frame", "prop": "x", "keys": [{"t": 0, "v": 0}, {"t": 1.5, "v": 200}]}
        ],
    }  # fmt: skip


class TestActingClock:
    def test_a_part_acts_while_it_or_a_parent_changes(self, racks: dict[str, Any]) -> None:
        racks["tracks"].append(
            {"part": "lamp", "prop": "opacity", "keys": [{"t": 0, "v": 1}, {"t": 1, "v": 1}]}
        )
        clock = ActingClock(SceneReader().parse(racks))
        assert clock.acting("doc", 0.5, STEP)
        assert not clock.acting("lamp", 0.5, STEP)
        assert not clock.acting("racks", 0.5, STEP)

    def test_only_parts_with_a_drawing_are_measured(self, racks: dict[str, Any]) -> None:
        assert drawn_parts(SceneReader().parse(racks)) == ["doc", "racks", "safe", "lamp"]


@requires_tools
class TestMeasured:
    def test_the_hidden_document_flickers_and_the_lamp_shows_whole(
        self, racks: dict[str, Any]
    ) -> None:
        scene = SceneReader().parse(racks)
        doc = VisibilityMeter().measure(scene, "doc", 1 / 12)
        lamp = VisibilityMeter().measure(scene, "lamp", 1 / 12)

        assert len(doc.samples) == 18
        assert any(line.startswith("doc: moves while under 30% visible") for line in doc.findings())
        assert any(line.startswith("doc: flickers") for line in doc.findings())
        assert {s.share for s in lamp.samples} == {1.0}

    def test_an_arm_behind_the_torso_acts_through_its_hand(self) -> None:
        figure = {
            "scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1.0,
            "parts": [
                {"id": "torso", "position": [100, 40], "art": "<rect width='40' height='60'/>"},
                {"id": "arm", "parent": "torso", "z": -1, "position": [20, 10], "pivot": [5, 0],
                 "art": "<rect width='10' height='40'/>"},
                {"id": "hand", "parent": "arm", "position": [5, 40], "pivot": [5, 0],
                 "art": "<rect width='10' height='60'/>"},
            ],
            "tracks": [
                {"part": "arm", "prop": "rotate", "keys": [{"t": 0, "v": 0}, {"t": 1, "v": 10}]}
            ],
        }  # fmt: skip
        arm = VisibilityMeter().measure(SceneReader().parse(figure), "arm", 0.25)

        assert max(s.share or 0.0 for s in arm.samples) < 0.3
        assert arm.findings() == []

    def test_the_command_lists_the_walled_in_part_and_fails(
        self, racks: dict[str, Any], tmp_path: Path
    ) -> None:
        scene = tmp_path / "racks.json"
        scene.write_text(json.dumps(racks))
        printed = io.StringIO()
        argv = ["scene", "visibility", str(scene), "--part", "safe", "--part", "lamp"]
        assert app.main(argv, printed, io.StringIO()) == app.EXIT_FAILED
        assert "safe: never shows, at most 0% visible" in printed.getvalue()
        assert "lamp: 100% visible on average" in printed.getvalue()
