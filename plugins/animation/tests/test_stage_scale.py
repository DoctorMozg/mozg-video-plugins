"""`animkit stage scale`: every length of a stage by one factor, so a miniature look blurs it like a
model set, with keyed focus and lights scaled too and nothing below what a stage takes."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from animkit.app import main
from animkit.scene_model import SceneError
from animkit.stage_model import MIN_FOCUS_M, MIN_METRES, StageReader
from animkit.stage_scale import StageScaler
from stage_builders import save_stage, stage_folder

BY = 0.2


@pytest.fixture
def stage(tmp_path: Path) -> dict[str, Any]:
    """The builder stage with a keyed object, a keyed focus, a point light and a ground size."""
    found = stage_folder(tmp_path)
    found["camera"]["focus"] = {"distance": 4.0, "f_stop": 2.8}
    found["camera"]["keys"][0]["focus"] = {"distance": 3.0}
    found["lights"].append({"id": "bulb", "kind": "point", "at": [1.0, 2.0, 0.5], "intensity": 2})
    found["ground"] = {"size": [12, 8]}
    puppet = found["objects"][3]
    puppet["keys"] = [{"t": 1, "x": 2.0, "opacity": 0.5}]
    return found


def scaled(stage: dict[str, Any], scaler: StageScaler | None = None) -> dict[str, Any]:
    return (scaler or StageScaler(BY)).scale(stage)


def obj(stage: dict[str, Any], ident: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in stage["objects"] if item["id"] == ident)
    return found


class TestScale:
    def test_every_length_is_scaled_and_angles_times_and_the_lens_stay(
        self, stage: dict[str, Any]
    ) -> None:
        out = scaled(stage)

        camera = out["camera"]
        assert camera["position"] == pytest.approx([0, 0.32, 1.2])
        assert camera["target"] == "house"
        assert camera["fov_y"] == 38
        assert camera["keys"][0]["position"] == pytest.approx([0, 0.28, 1.0])
        assert camera["keys"][0]["t"] == 1
        assert camera["focus"] == {"distance": pytest.approx(0.8), "f_stop": 2.8}
        assert camera["keys"][0]["focus"] == {"distance": pytest.approx(0.6)}
        assert out["lights"][1]["at"] == pytest.approx([0.2, 0.4, 0.1])
        assert out["lights"][1]["intensity"] == pytest.approx(2 * BY**2)
        assert out["lights"][0] == stage["lights"][0]
        assert out["ground"] == {"size": pytest.approx([2.4, 1.6])}
        assert obj(out, "house")["height"] == pytest.approx(0.48)
        assert obj(out, "crate")["size"] == pytest.approx([0.1, 0.1, 0.1])
        puppet = obj(out, "puppet")
        assert puppet["position"] == pytest.approx([0.24, 0, 0.2])
        assert puppet["keys"] == [{"t": 1, "x": pytest.approx(0.4), "opacity": 0.5}]

    def test_the_source_is_not_changed(self, stage: dict[str, Any]) -> None:
        before = json.dumps(stage)

        StageScaler(BY).scale(stage)

        assert json.dumps(stage) == before

    def test_a_ground_without_a_size_gets_the_default_scaled(self, stage: dict[str, Any]) -> None:
        del stage["ground"]

        assert scaled(stage)["ground"] == {"size": pytest.approx([4.0, 4.0])}

    def test_a_length_below_the_floor_is_held_there_and_named(self, stage: dict[str, Any]) -> None:
        stage["camera"]["focus"] = {"distance": 0.1}
        obj(stage, "lamp")["size"] = [0.01, 0.4, 0.01]
        scaler = StageScaler(BY)

        out = scaled(stage, scaler)

        assert obj(out, "lamp")["size"] == pytest.approx([MIN_METRES, 0.08, MIN_METRES])
        assert out["camera"]["focus"]["distance"] == MIN_FOCUS_M
        assert scaler.floored == ["focus.distance", "objects lamp.size", "objects lamp.size"]

    @pytest.mark.parametrize("by", [0, -1, float("nan"), True, "0.2"])
    def test_a_factor_that_is_no_positive_number_is_refused(self, by: object) -> None:
        with pytest.raises(SceneError, match="the scale must be a number above 0"):
            StageScaler(by)  # type: ignore[arg-type]

    def test_a_version_1_stage_is_refused_with_the_migrate_hint(
        self, stage: dict[str, Any]
    ) -> None:
        stage["stage_version"] = 1

        with pytest.raises(SceneError, match="run `animkit migrate` first"):
            StageScaler(BY).scale(stage)


class TestTheCommand:
    def run(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        return main(["stage", "scale", *argv], out, err), out.getvalue(), err.getvalue()

    def test_it_writes_a_new_stage_that_reads(self, tmp_path: Path, stage: dict[str, Any]) -> None:
        source = save_stage(tmp_path, stage)
        new = tmp_path / "table.json"

        status, out, err = self.run(str(source), "--by", "0.2", "--out", str(new))

        assert status == 0, err
        assert out == f"wrote {new}: {source} scaled by 0.2\n"
        read = StageReader().read(new)
        assert read.camera.position == pytest.approx((0, 0.32, 1.2))

    def test_an_existing_output_is_refused_and_kept(
        self, tmp_path: Path, stage: dict[str, Any]
    ) -> None:
        source = save_stage(tmp_path, stage)

        status, _, err = self.run(str(source), "--by", "0.2", "--out", str(source))

        assert status != 0
        assert "already exists" in err
        assert json.loads(source.read_text(encoding="utf-8")) == stage
