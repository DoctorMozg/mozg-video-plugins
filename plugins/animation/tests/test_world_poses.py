"""Every part's world pose at sampled frames, held equal to poses recorded from earlier code."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from anim_rig import FIXTURES
from animkit.migrate import SceneMigration, StageMigration
from animkit.render import stage_params
from animkit.scene import SceneReader
from animkit.stage_model import StageReader
from stage_builders import stage_folder

GOLDEN = FIXTURES / "golden"
SCENES = [FIXTURES / "pendulum.json", FIXTURES / "robot_walk.json", GOLDEN / "moves.json"]
STAGES = [GOLDEN / "props.json"]
JS = Path(__file__).parent / "js"
SAMPLES = 16
TOLERANCE = 1e-6

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="world poses run on node")


def frames_of(fps: float, duration_s: float) -> list[int]:
    last = round(fps * duration_s) - 1
    return sorted({round(i * last / (SAMPLES - 1)) for i in range(SAMPLES)})


Poses = dict[str, dict[str, list[float]]]


def run_poses(script: str, params: object, frames: list[int], tmp_path: Path) -> Poses:
    page = tmp_path / "page.json"
    page.write_text(json.dumps(params), encoding="utf-8")
    done = subprocess.run(
        ["node", str(JS / script), str(page), *map(str, frames)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    poses: Poses = json.loads(done.stdout)
    return poses


def scene_poses(path: Path, tmp_path: Path) -> Poses:
    """The golden scenes stay at version 1, so each is migrated before it is read."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["scene_version"] == 1:
        data = SceneMigration().run(data).document
    scene = SceneReader().parse(data, path.parent)
    frames = frames_of(float(scene.fps), scene.duration_s)
    return run_poses("world_poses.js", scene.page_params(), frames, tmp_path)


def stage_poses(path: Path, tmp_path: Path) -> Poses:
    stage = StageReader().parse(StageMigration().run(json.loads(path.read_text())).document, None)
    frames = frames_of(float(stage.fps), stage.duration_s)
    return run_poses("stage_poses.js", stage_params(stage), frames, tmp_path)


def held_equal(poses: Poses, name: str) -> None:
    golden = GOLDEN / f"{name}.poses.json"
    if os.environ.get("ANIMKIT_WRITE_GOLDEN") == "1":
        golden.write_text(json.dumps(poses, indent=2) + "\n", encoding="utf-8")
    recorded = json.loads(golden.read_text(encoding="utf-8"))

    assert poses.keys() == recorded.keys()
    for frame, parts in recorded.items():
        assert poses[frame].keys() == parts.keys(), frame
        for part, matrix in parts.items():
            got = poses[frame][part]
            assert all(abs(a - b) <= TOLERANCE for a, b in zip(got, matrix, strict=True)), (
                f"frame {frame}, {part}: {got} != {matrix}"
            )


@needs_node
class TestTheRecordedPoses:
    @pytest.mark.parametrize("path", SCENES, ids=lambda p: p.stem)
    def test_every_part_of_a_scene_stands_where_it_stood(self, path: Path, tmp_path: Path) -> None:
        held_equal(scene_poses(path, tmp_path), path.stem)

    @pytest.mark.parametrize("path", STAGES, ids=lambda p: p.stem)
    def test_every_object_of_a_stage_stands_where_it_stood(
        self, path: Path, tmp_path: Path
    ) -> None:
        held_equal(stage_poses(path, tmp_path), path.stem)


# One chain in both formats. A front view maps a stage's metres to a scene's pixels: x times
# PX_PER_M, y flipped (y down) and a roll about z read clockwise, so 2D rotate = -roll.
PX_PER_M = 100
CHAIN = [("body", None, (0.0, 1.0)), ("arm", "body", (0.5, 0.0)), ("hand", "arm", (0.4, 0.0)),
         ("paper", "hand", (0.1, 0.0))]  # fmt: skip
ARM_ROLL = (40.0, 90.0)


def chain_scene() -> dict[str, object]:
    parts = [
        {"id": ident, **({"parent": parent} if parent else {}), "pivot": [0, 0],
         "position": [x * PX_PER_M, -y * PX_PER_M], "art": '<rect width="4" height="4"/>',
         **({"rotate": -ARM_ROLL[0]} if ident == "arm" else {})}
        for ident, parent, (x, y) in CHAIN
    ]  # fmt: skip
    keys = [{"t": 0, "v": -ARM_ROLL[0]}, {"t": 1, "v": -ARM_ROLL[1], "ease": "linear"}]
    return {"scene_version": 2, "size": [320, 180], "fps": 24, "duration_s": 1, "parts": parts,
            "tracks": [{"part": "arm", "prop": "rotate", "keys": keys}]}  # fmt: skip


def chain_stage(folder: Path) -> dict[str, Any]:
    stage = stage_folder(folder)
    stage["duration_s"] = 1
    stage["objects"] = [
        {"id": ident, "kind": "box", "size": [0.1, 0.1, 0.1],
         **({"parent": parent} if parent else {}), "position": [x, y, 0],
         **({"rotate": [0, 0, ARM_ROLL[0]],
             "keys": [{"t": 1, "roll": ARM_ROLL[1], "ease": "linear"}]} if ident == "arm" else {})}
        for ident, parent, (x, y) in CHAIN
    ]  # fmt: skip
    stage["camera"]["target"] = [0, 1, 0]
    stage["camera"].pop("keys", None)
    return stage


@needs_node
class TestOneRuleInBothFormats:
    def test_a_chain_written_as_a_scene_and_as_a_stage_puts_every_pivot_in_the_same_place(
        self, tmp_path: Path
    ) -> None:
        frames = [0, 6, 12, 23]
        scene = SceneReader().parse(chain_scene(), tmp_path)
        flat = run_poses("world_poses.js", scene.page_params(), frames, tmp_path)
        stage = StageReader().parse(chain_stage(tmp_path), tmp_path)
        deep = run_poses("stage_poses.js", stage_params(stage), frames, tmp_path)

        for frame in map(str, frames):
            for ident, _, _ in CHAIN:
                # The pivots sit at the origin of each node: a 2D matrix's e, f; a 3D one's tx, ty.
                x2, y2 = flat[frame][ident][4:6]
                x3, y3 = deep[frame][ident][3], deep[frame][ident][7]
                assert (x2, y2) == pytest.approx((x3 * PX_PER_M, -y3 * PX_PER_M), abs=1e-4), (
                    f"frame {frame}, {ident}"
                )
