"""Stage compare: colour maths against published values, and each planted difference moving the
metric that should notice it."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from anim_rig import requires_tools
from animkit.app import main
from animkit.stage_compare import (
    Comparison,
    StageCompareError,
    StageComparer,
    ciede2000,
    compare,
    srgb_to_lab,
    transport_cost,
)
from PIL import Image, ImageDraw
from stage_builders import save_stage, stage_folder

SIZE = (270, 480)
SKY, GROUND = (196, 214, 230), (178, 150, 112)
BLOCKS = {
    "house": ((40, 150, 150, 300), (200, 120, 90)),
    "crate": ((170, 250, 230, 310), (110, 90, 70)),
    "puppet": ((190, 180, 230, 300), (230, 80, 70)),
}


def frame(
    horizon: float = 0.55,
    skip: str | None = None,
    recolour: dict[str, tuple[int, int, int]] | None = None,
) -> Image.Image:
    """A drawn set: sky, ground from `horizon` down, three blocks, with fixed fine grain."""
    colours = {
        "sky": SKY,
        "ground": GROUND,
        **{k: v[1] for k, v in BLOCKS.items()},
        **(recolour or {}),
    }
    picture = Image.new("RGB", SIZE, colours["sky"])
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, round(SIZE[1] * horizon), SIZE[0], SIZE[1]), fill=colours["ground"])
    for name, (box, _) in BLOCKS.items():
        if name != skip:
            draw.rectangle(box, fill=colours[name])
            draw.line((box[0], box[1], box[2], box[3]), fill=(40, 40, 40), width=3)
    grain = np.random.default_rng(7).normal(0, 4, (SIZE[1], SIZE[0], 1))
    return Image.fromarray(
        np.clip(np.asarray(picture, np.float64) + grain, 0, 255).astype(np.uint8)
    )


class TestColourMaths:
    @pytest.mark.parametrize(
        ("lab1", "lab2", "expected"),
        [  # Sharma, Wu and Dalal (2005), table 1, pairs 1, 2, 3 and 7
            ((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
            ((50, 3.1571, -77.2803), (50, 0, -82.7485), 2.8615),
            ((50, 2.8361, -74.0200), (50, 0, -82.7485), 3.4412),
            ((50, 0, 0), (50, -1, 2), 2.3669),
        ],
    )
    def test_ciede2000_matches_the_published_pairs(
        self, lab1: tuple[float, ...], lab2: tuple[float, ...], expected: float
    ) -> None:
        assert float(ciede2000(np.array(lab1), np.array(lab2))) == pytest.approx(expected, abs=1e-4)

    def test_white_and_black_land_at_the_ends_of_lightness(self) -> None:
        lab = srgb_to_lab(np.array([[255.0, 255, 255], [0, 0, 0]]))
        assert lab == pytest.approx(np.array([[100, 0, 0], [0, 0, 0]]), abs=0.01)

    def test_transport_moves_mass_the_cheapest_way(self) -> None:
        cost = np.array([[1.0, 4.0], [3.0, 1.0]])
        assert transport_cost(np.array([0.5, 0.5]), np.array([0.5, 0.5]), cost) == pytest.approx(
            1.0
        )
        assert transport_cost(np.array([0.5, 0.5]), np.array([1.0, 0.0]), cost) == pytest.approx(
            2.0
        )


class TestMetrics:
    @pytest.fixture(scope="class")
    def same(self) -> Comparison:
        return compare(frame(), frame())

    def test_identical_frames_score_perfect(self, same: Comparison) -> None:
        assert same.ssim_mean == pytest.approx(1.0, abs=1e-9)
        assert same.palette_distance == pytest.approx(0.0, abs=1e-6)
        assert same.tone_distance == 0.0
        assert same.edges[0] == same.edges[1]

    def test_a_shifted_palette_moves_the_palette_more_than_the_structure(self) -> None:
        shifted = compare(
            frame(), frame(recolour={"house": (90, 120, 200), "ground": (120, 160, 110)})
        )
        assert shifted.palette_distance > 10
        assert shifted.ssim_mean > 0.85

    def test_a_missing_object_drops_the_structure_where_it_stood(self) -> None:
        missing = compare(frame(), frame(skip="house"))
        values = np.array(missing.ssim)
        assert missing.worst_region()[0] in {"left", "centre"}
        assert values[0].min() > 0.95
        assert missing.edge_regions[1][0] < 0

    def test_a_wrong_horizon_drops_the_rows_it_crosses(self) -> None:
        moved = compare(frame(), frame(horizon=0.42))
        values = np.array(moved.ssim)
        assert values[1].mean() < values[0].mean()
        assert values[1].mean() < values[2].mean()


class TestSheet:
    def test_the_command_writes_a_new_sheet_and_prints_metrics(self, tmp_path: Path) -> None:
        frame().save(tmp_path / "ref.png")
        frame(skip="crate").save(tmp_path / "shot.png")
        out = io.StringIO()
        args = ["stage", "compare", str(tmp_path / "ref.png"), str(tmp_path / "shot.png")]

        code = main([*args, "--out", str(tmp_path / "sheet.png"), "--json"], out, io.StringIO())

        assert code == 0
        assert json.loads(out.getvalue())["ssim"]["mean"] < 1
        with Image.open(tmp_path / "sheet.png") as sheet:
            assert sheet.width > 4 * sheet.height // 2

    def test_an_existing_sheet_is_never_overwritten(self, tmp_path: Path) -> None:
        frame().save(tmp_path / "ref.png")
        (tmp_path / "sheet.png").write_bytes(b"kept")
        with pytest.raises(StageCompareError, match="never overwrites"):
            StageComparer().run(
                tmp_path / "ref.png", tmp_path / "ref.png", 0, tmp_path / "sheet.png"
            )
        assert (tmp_path / "sheet.png").read_bytes() == b"kept"

    def test_a_reference_of_another_aspect_is_cropped_not_stretched(self) -> None:
        wide = Image.new("RGB", (960, 480), (10, 10, 10))
        wide.paste(frame(), (345, 0))
        assert compare(wide, frame()).ssim_mean == pytest.approx(1.0, abs=0.02)


@requires_tools
def test_a_stage_file_is_drawn_at_the_moment_asked(tmp_path: Path) -> None:
    stage = stage_folder(tmp_path)
    stage["size"] = [160, 284]
    path = save_stage(tmp_path, stage)
    comparer = StageComparer()
    shot = comparer.scene_frame(path, 0.5)
    shot.save(tmp_path / "ref.png")

    result = comparer.run(tmp_path / "ref.png", path, 0.5, tmp_path / "sheet.png")

    assert shot.size == (160, 284)
    assert result.ssim_mean > 0.97
    with pytest.raises(StageCompareError, match="outside the stage"):
        comparer.scene_frame(path, 3.0)
