"""The example files in the format references read as they are written."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from animkit.scene import SceneReader
from animkit.stage_model import StageReader
from stage_builders import write_card, write_glb

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def example(reference: Path, heading: str) -> dict[str, Any]:
    """The first JSON block under the heading."""
    section = reference.read_text(encoding="utf-8").split(f"## {heading}", 1)[1]
    found = re.search(r"```json\n(.*?)\n```", section, re.DOTALL)
    assert found, f"{reference.name} has no JSON block under {heading}"
    data: dict[str, Any] = json.loads(found.group(1))
    return data


class TestTheReferenceExamples:
    def test_the_small_scene_reads(self, tmp_path: Path) -> None:
        data = example(SKILLS / "anim-shot/references/scene-format.md", "A small scene")

        scene = SceneReader().parse(data, tmp_path)

        assert scene.parts[0].position == (120, 300)

    def test_the_stage_that_checks_reads_with_its_mesh_and_frames_beside_it(
        self, tmp_path: Path
    ) -> None:
        data = example(SKILLS / "anim-stage/references/stage-format.md", "A stage that checks")
        write_glb(tmp_path / "house.glb")
        (tmp_path / "fox-walk").mkdir()
        write_card(tmp_path / "fox-walk" / "0001.png")

        stage = StageReader().parse(data, tmp_path)

        lamp = next(item for item in stage.objects if item.id == "lamp")
        assert (lamp.place.parent, lamp.place.rests) == ("crate", "on")
