from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from animkit import app
from animkit.graphics import GraphicsRenderer
from animkit.render import StageRenderer
from animkit.stage_camera import (
    CameraEstimate,
    CameraEstimator,
    Floats,
    StageCameraError,
    from_intrinsics,
    view_plane,
)
from animkit.stage_model import StageReader
from PIL import Image
from stage_builders import save_stage, stage_folder

SHIFT = 0.7
SCALE = 2.5


def point_map(fov_y: float, pitch: float, roll: float, height: float) -> tuple[Floats, Floats]:
    """What MoGe-2 would see of a floor and a back wall 6 m ahead: OpenCV axes, z shifted by
    SHIFT and divided by SCALE, as its affine output is."""
    rows, cols = 120, 68
    grid_u, grid_v = view_plane(cols, rows)
    aspect = cols / rows
    focal = (1 / math.sqrt(1 + aspect**2)) / math.tan(math.radians(fov_y / 2))
    rays = np.stack([grid_u / focal, grid_v / focal, np.ones_like(grid_u)], -1)
    p, r = math.radians(pitch), math.radians(roll)
    up = np.array([math.sin(r) * math.cos(p), -math.cos(r) * math.cos(p), math.sin(p)])
    ahead = np.array([0.0, 0.0, 1.0]) - math.sin(p) * up
    ahead /= np.linalg.norm(ahead)
    with np.errstate(divide="ignore"):
        to_floor = np.where(rays @ up < 0, -height / (rays @ up), np.inf)
        to_wall = np.where(rays @ ahead > 0, 6.0 / (rays @ ahead), np.inf)
    reach = np.minimum(to_floor, to_wall)
    mask = np.isfinite(reach)
    points = rays * np.where(mask, reach, 1.0)[..., None]
    points = points / SCALE
    points[..., 2] -= SHIFT
    return points.astype(np.float32), mask.astype(np.float32)


def fake(points: Floats, mask: Floats) -> CameraEstimator:
    return CameraEstimator(lambda image: (points, mask, SCALE))


def picture() -> Image.Image:
    return Image.new("RGB", (68, 120), (120, 110, 100))


class TestSolve:
    @pytest.mark.parametrize(
        ("fov_y", "pitch", "roll", "height"),
        [(35.0, -17.3, 0.0, 1.6), (60.0, -8.0, 4.0, 1.1), (24.0, -30.0, -6.0, 3.2)],
    )
    def test_a_known_camera_is_recovered_from_its_point_map(
        self, fov_y: float, pitch: float, roll: float, height: float
    ) -> None:
        found = fake(*point_map(fov_y, pitch, roll, height)).estimate(picture())

        assert found.fov_y == pytest.approx(fov_y, abs=0.3)
        assert found.pitch == pytest.approx(pitch, abs=0.3)
        assert found.roll == pytest.approx(roll, abs=0.3)
        assert found.height_m == pytest.approx(height, rel=0.02)
        assert found.warnings == ()

    def test_a_frame_without_geometry_is_refused(self) -> None:
        points, mask = point_map(35, -17, 0, 1.6)
        with pytest.raises(StageCameraError, match="almost no geometry"):
            fake(points, np.zeros_like(mask)).estimate(picture())

    def test_a_bottom_that_is_not_floor_warns_that_pitch_is_unsure(self) -> None:
        # Bottom points slide along their own rays: the lens holds, the floor turns rough.
        points, mask = point_map(35, -17, 0, 1.6)
        bottom = points[60:]
        bottom[..., 2] += SHIFT
        bottom *= (
            np.random.default_rng(1).uniform(0.5, 1.5, (*bottom.shape[:2], 1)).astype(np.float32)
        )
        bottom[..., 2] -= SHIFT

        found = fake(points, mask).estimate(picture())

        assert found.fov_y == pytest.approx(35, abs=0.3)
        assert "lies on one floor" in found.warnings[0]

    def test_a_frame_without_floor_still_gives_the_lens(self) -> None:
        points, mask = point_map(35, -17, 0, 1.6)
        mask[60:] = 0

        found = fake(points, mask).estimate(picture())

        assert found.fov_y == pytest.approx(35, abs=0.3)
        assert (found.pitch, found.roll, found.height_m) == (None, None, None)
        assert "no floor" in found.warnings[0]


class TestCameraBlock:
    def test_the_block_aims_at_the_floor_origin_at_the_estimated_pitch(self) -> None:
        block = CameraEstimate(
            fov_y=35, source="test", pitch=-20, roll=2, height_m=1.6
        ).stage_camera("wide")
        (_, y, z), (_, ty, tz) = block["position"], block["target"]

        assert math.degrees(math.atan2(ty - y, z - tz)) == pytest.approx(-20, abs=0.01)
        assert (y, ty, block["intent"], block["roll"]) == (1.6, 0, "wide", 2)

    def test_a_level_camera_looks_ahead_and_the_block_reads_as_a_stage_camera(
        self, tmp_path: Path
    ) -> None:
        estimate = CameraEstimate(fov_y=150, source="test", pitch=1.0, roll=80)
        block = estimate.stage_camera("medium")
        stage = stage_folder(tmp_path)
        stage["camera"] = block

        read = StageReader().parse(stage, tmp_path)

        assert (block["fov_y"], block["roll"], block["position"][2]) == (120, 45, 8.0)
        assert read.camera.fov_y == 120

    def test_the_horizon_row_follows_pitch(self) -> None:
        level = CameraEstimate(fov_y=40, source="test", pitch=0.0)
        down = CameraEstimate(fov_y=40, source="test", pitch=-20.0)
        assert level.horizon_row() == pytest.approx(0.5)
        assert down.horizon_row() == pytest.approx(
            0.5 - 0.5 * math.tan(math.radians(20)) / math.tan(math.radians(20))
        )
        assert CameraEstimate(fov_y=40, source="test").horizon_row() is None

    def test_an_unknown_intent_is_refused(self) -> None:
        with pytest.raises(StageCameraError, match="intent must be one of"):
            CameraEstimate(fov_y=40, source="test").stage_camera("hero")


class TestIntrinsics:
    def write(self, tmp_path: Path, answer: object) -> Path:
        path = tmp_path / "moge3.json"
        path.write_text(json.dumps(answer), encoding="utf-8")
        return path

    def test_fov_y_is_taken_and_the_rest_is_flagged_unknown(self, tmp_path: Path) -> None:
        found = from_intrinsics(self.write(tmp_path, {"fov_y": 41.5, "fov_x": 24.0}))
        assert (found.fov_y, found.pitch, found.height_m) == (41.5, None, None)
        assert "set them by eye" in found.warnings[0]

    def test_normalised_intrinsics_give_the_lens_when_fov_y_is_missing(
        self, tmp_path: Path
    ) -> None:
        found = from_intrinsics(
            self.write(tmp_path, {"intrinsics": [[0.9, 0, 0.5], [0, 1.0, 0.5], [0, 0, 1]]})
        )
        assert found.fov_y == pytest.approx(2 * math.degrees(math.atan(0.5)))

    @pytest.mark.parametrize(
        ("answer", "message"),
        [
            ({"mask": {}}, "neither fov_y nor intrinsics"),
            ({"fov_y": 0}, "between 0 and 180"),
            ([1, 2], "answer object"),
        ],
    )
    def test_a_bad_answer_is_refused(self, tmp_path: Path, answer: object, message: str) -> None:
        with pytest.raises(StageCameraError, match=message):
            from_intrinsics(self.write(tmp_path, answer))

    def test_the_command_prints_the_block_and_the_estimate(self, tmp_path: Path) -> None:
        ref = tmp_path / "ref.png"
        picture().save(ref)
        args = app.build_parser().parse_args(["stage", "camera", str(ref), "--intent", "close"])
        out = io.StringIO()

        assert app.run_stage_camera(args, out, fake(*point_map(35, -17.3, 0, 1.6))) == 0
        report = json.loads(out.getvalue())
        assert report["camera"]["intent"] == "close"
        assert report["estimate"]["source"] == "moge-2-vitl-normal"
        assert report["estimate"]["pitch"] == pytest.approx(-17.3, abs=0.3)


def bench_stage(folder: Path) -> dict[str, Any]:
    """A ground with a grid of primitives, a house and a card: enough perspective to read."""
    stage = stage_folder(folder)
    objects = [item for item in stage["objects"] if item["id"] == "puppet"]
    objects.append(
        {"id": "house", "kind": "mesh", "file": "house.glb", "height": 1.4, "position": [0, 0, -3]}
    )
    shapes = (("box", [0.5, 0.45, 0.5]), ("cylinder", [0.5, 0.6, 0.5]), ("sphere", [0.5, 0.5, 0.5]))
    for k, (x, z) in enumerate((x, z) for x in (-3, -1.5, 0, 1.5, 3) for z in (-1, 1.5)):
        kind, size = shapes[k % 3]
        objects.append({"id": f"p{k}", "kind": kind, "size": size, "position": [x, 0, z]})
    stage.update(objects=objects, ground={"colour": "#b8a88a"})
    return stage


BENCH = (  # size, fov_y, position, target
    ([960, 540], 50, [0, 2.2, 8], [0, 0.3, 0]),
    ([960, 540], 28, [1, 2.6, 14], [0, 0.5, 0]),
    ([540, 960], 38, [-2, 1.4, 7], [0, 0.6, 0]),
    ([960, 540], 40, [0, 5, 7], [0, 0, 0]),
)


@pytest.mark.live_ml
def test_moge2_recovers_the_cameras_of_stage_renders(tmp_path: Path) -> None:
    # The first guess (fov and pitch within 3 degrees) missed: on 2026-11-22 these frames read
    # fov -2.4 to +10.9 and pitch 0.8 to 5.1 low; 12 EXIF photos read fov median 4.7, max 10.
    graphics, estimator = GraphicsRenderer(), CameraEstimator.from_cache()
    fov_errors = []
    for size, fov_y, position, target in BENCH:
        stage = bench_stage(tmp_path)
        stage.update(size=size, camera={"intent": "wide", "fov_y": fov_y, "position": position,
                                        "target": target})  # fmt: skip
        job = StageRenderer(graphics).job(StageReader().read(save_stage(tmp_path, stage)))
        png = graphics.sample(job, [0.0])[0].png
        assert png is not None
        (tmp_path / "reference.png").write_bytes(png)
        dx, dy, dz = (t - p for t, p in zip(target, position, strict=True))

        found = estimator.estimate_file(tmp_path / "reference.png")

        fov_errors.append(abs(found.fov_y - fov_y))
        assert found.pitch == pytest.approx(math.degrees(math.atan2(dy, math.hypot(dx, dz))), abs=6)
        assert found.roll == pytest.approx(0, abs=2)
    assert sorted(fov_errors)[len(fov_errors) // 2] <= 5
    assert max(fov_errors) <= 12
