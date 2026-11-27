"""Frame-by-frame drawing: exposure sheets that time a part's drawings frame by frame."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.render import SceneRenderer
from animkit.scene import SceneReader
from animkit.scene_model import SceneError
from animkit.visibility import VisibilityMeter


@pytest.fixture
def flipbook(pendulum: dict[str, Any]) -> dict[str, Any]:
    """The pendulum with a part drawn three ways, two seconds long."""
    pendulum["duration_s"] = 2
    pendulum["parts"].append(
        {"id": "flame", "swaps": {name: "<rect/>" for name in ("f1", "f2", "f3")}}
    )
    return pendulum


def sheet(scene: dict[str, Any], **fields: object) -> list[tuple[int, str]]:
    """The flame's drawings as (frame, drawing) pairs at 24 fps."""
    scene["actions"] = [{"do": "exposure", "part": "flame", **fields}]
    track = next(t for t in SceneReader().parse(scene).tracks if t.part == "flame")
    assert track.stepping == 1
    return [(round(key.t * 24), str(key.v)) for key in track.keys]


class TestExposureSheet:
    def test_each_drawing_holds_for_its_frames(self, flipbook: dict[str, Any]) -> None:
        assert sheet(flipbook, sheet=[["f1", 2], ["f2", 3], ["f3", 1]]) == [
            (0, "f1"), (2, "f2"), (5, "f3")
        ]  # fmt: skip

    def test_a_looped_sheet_repeats_until_its_end(self, flipbook: dict[str, Any]) -> None:
        drawn = sheet(flipbook, sheet=[["f1", 2], ["f2", 2], ["f3", 2]], loop=True, end=0.5)
        assert drawn == [(f, f"f{f // 2 % 3 + 1}") for f in range(0, 12, 2)]

    def test_a_late_sheet_shows_the_first_swap_until_it_starts(
        self, flipbook: dict[str, Any]
    ) -> None:
        assert sheet(flipbook, sheet=[["f2", 4], ["f3", 4]], start=0.5)[:2] == [
            (0, "f1"),
            (12, "f2"),
        ]

    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            ({"sheet": [["f9", 2]]}, "part flame has no drawing 'f9'"),
            ({"sheet": [["f1", 0]]}, "frames must be a whole number 1 to 240"),
            ({"sheet": [["f1"]]}, r"must be \[drawing, frames\]"),
            (
                {"sheet": [["f1", 40], ["f2", 20]]},
                "the sheet runs 60 frames from frame 0, past frame 48",
            ),
            ({"sheet": []}, "non-empty list of"),
        ],
        ids=["undrawn", "zero frames", "short row", "too long", "empty"],
    )
    def test_a_bad_sheet_names_the_fault(
        self, flipbook: dict[str, Any], fields: dict[str, object], message: str
    ) -> None:
        with pytest.raises(SceneError, match=message):
            sheet(flipbook, **fields)


class TestBoil:
    def test_the_page_gets_the_boil_with_its_defaults(self, flipbook: dict[str, Any]) -> None:
        flipbook["parts"][-1]["boil"] = {"amount": 2, "seed": 7}
        parts = SceneReader().parse(flipbook).page_params()["parts"]
        assert isinstance(parts, list)
        assert parts[-1]["boil"] == {
            "amount": 2.0, "drawings": 3, "frames": 2, "seed": 7, "grain": 0.05
        }  # fmt: skip

    @pytest.mark.parametrize(
        ("boil", "message"),
        [
            ({"amount": 0}, "amount must be above 0 and at most 20"),
            ({"drawings": 1}, "drawings must be a whole number 2 to 12"),
            ({"frames": 2.5}, "frames must be a whole number 1 to 12"),
            ({"grain": 1}, "grain must be 0.005 to 0.5"),
            ({"wobble": 1}, "has no field wobble"),
        ],
        ids=["still", "one drawing", "half frames", "coarse", "unknown"],
    )
    def test_a_bad_boil_names_the_fault(
        self, flipbook: dict[str, Any], boil: dict[str, object], message: str
    ) -> None:
        flipbook["parts"][-1]["boil"] = boil
        with pytest.raises(SceneError, match=message):
            SceneReader().parse(flipbook)


def frame_hashes(path: Path) -> list[str]:
    reply = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "framemd5", "-"],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return [
        line.rsplit(",", 1)[-1].strip() for line in reply.stdout.splitlines() if line[:1] != "#"
    ]


@requires_tools
def test_a_boil_cycles_its_drawings_and_renders_the_same_twice(
    pendulum: dict[str, Any], tmp_path: Path
) -> None:
    pendulum.pop("background")
    pendulum["duration_s"] = 0.5
    pendulum["tracks"] = []
    pendulum["parts"] = [
        {"id": "ring", "position": [160, 90], "boil": {"amount": 3, "seed": 4},
         "art": '<circle r="50" fill="none" stroke="#2d3142" stroke-width="6"/>'}
    ]  # fmt: skip
    scene = SceneReader().parse(pendulum)
    first, second = tmp_path / "a.mov", tmp_path / "b.mov"
    SceneRenderer().render(scene, first)
    SceneRenderer().render(scene, second)
    hashes = frame_hashes(first)
    assert hashes == frame_hashes(second)
    assert hashes[0] == hashes[1] == hashes[6]
    assert len({hashes[0], hashes[2], hashes[4]}) == 3


@pytest.fixture
def flat_line(pendulum: dict[str, Any]) -> dict[str, Any]:
    """One stroke with no height, boiled: its box is empty, so a filter sized to it cuts it all."""
    pendulum["duration_s"] = 0.5
    pendulum["tracks"] = []
    pendulum["parts"] = [
        {"id": "rule", "position": [60, 90], "boil": {"amount": 3},
         "art": '<path d="M0,0 H200" stroke="#000" stroke-width="6" fill="none"/>'}
    ]  # fmt: skip
    return pendulum


@requires_tools
class TestFlatArt:
    def test_a_boiled_line_without_height_still_draws(
        self, flat_line: dict[str, Any], tmp_path: Path
    ) -> None:
        take = tmp_path / "line.mp4"
        SceneRenderer().render(SceneReader().parse(flat_line), take)
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(take), "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "gray", "-"],
            capture_output=True, check=True, timeout=60,
        ).stdout  # fmt: skip
        assert sum(1 for value in raw if value < 64) > 800

    def test_the_visibility_meter_sees_a_line_without_height(
        self, flat_line: dict[str, Any]
    ) -> None:
        seen = VisibilityMeter().measure(SceneReader().parse(flat_line), "rule", 0.25)
        assert {s.share for s in seen.samples} == {1.0}
