"""Depth: the model's input and output steps, the 16-bit map, and one real run of the model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from animkit import app
from animkit.depth import DepthError, DepthEstimator, disparity, model_input, model_size, save_depth
from animkit.weights import WeightsCache, pinned_model, weights_dir
from numpy.typing import NDArray
from PIL import Image, ImageDraw


def ramp(pixels: NDArray[np.float32]) -> NDArray[np.float32]:
    """A stand-in network: disparity grows down the picture, as for a floor seen from above."""
    _, _, height, width = pixels.shape
    rows = np.linspace(0.0, 5.0, height, dtype=np.float32)[:, None]
    return np.broadcast_to(rows, (height, width))[None].astype(np.float32)


class TestModelSteps:
    @pytest.mark.parametrize(
        ("size", "expected"),
        [((1376, 768), (924, 518)), ((768, 1376), (518, 924)), ((518, 518), (518, 518)),
         ((300, 200), (518, 350)), ((10, 10), (518, 518))],
    )  # fmt: skip
    def test_the_side_nearer_its_scale_sets_it_and_both_are_multiples_of_14(
        self, size: tuple[int, int], expected: tuple[int, int]
    ) -> None:
        assert model_size(*size) == expected

    def test_a_picture_without_pixels_is_refused(self) -> None:
        with pytest.raises(DepthError, match="0x10 has no pixels"):
            model_size(0, 10)

    def test_the_input_is_nchw_and_normalised_with_imagenet_values(self) -> None:
        pixels = model_input(Image.new("RGB", (28, 14), (124, 116, 104)))
        # Width scales least (18.5x): 518 wide, 259 high rounded to 252, as the reference does.
        assert pixels.shape == (1, 3, 252, 518)
        assert pixels.dtype == np.float32
        assert np.abs(pixels).max() < 0.01

    def test_the_output_grows_to_the_picture_and_spans_0_to_1(self) -> None:
        depth = disparity(ramp(np.zeros((1, 3, 37, 70), np.float32)), (140, 74))
        assert depth.shape == (74, 140)
        assert (float(depth.min()), float(depth.max())) == (0.0, 1.0)
        assert depth[-1].mean() > depth[0].mean()

    def test_a_flat_output_is_all_zero_not_noise(self) -> None:
        depth = disparity(np.full((1, 14, 14), 3.0, np.float32), (20, 10))
        assert not depth.any()


class TestDepthFile:
    def test_the_map_is_16_bit_with_white_the_nearest(self, tmp_path: Path) -> None:
        estimator = DepthEstimator(ramp)
        Image.new("RGB", (64, 32), "#88aacc").save(tmp_path / "panel.png")
        save_depth(estimator.estimate_file(tmp_path / "panel.png"), tmp_path / "depth.png")
        with Image.open(tmp_path / "depth.png") as saved:
            values = np.asarray(saved)
        assert values.dtype == np.uint16
        assert (int(values[0].mean()), int(values[-1].mean())) == (0, 65535)

    def test_an_existing_file_is_never_overwritten(self, tmp_path: Path) -> None:
        (tmp_path / "depth.png").write_bytes(b"kept")
        with pytest.raises(DepthError, match="never overwrites"):
            save_depth(np.zeros((2, 2), np.float32), tmp_path / "depth.png")
        assert (tmp_path / "depth.png").read_bytes() == b"kept"

    def test_the_map_is_a_png(self, tmp_path: Path) -> None:
        with pytest.raises(DepthError, match=r"is a \.png, got depth\.jpg"):
            save_depth(np.zeros((2, 2), np.float32), tmp_path / "depth.jpg")

    def test_a_file_that_is_no_picture_is_one_message(self, tmp_path: Path) -> None:
        (tmp_path / "panel.png").write_text("not a picture", encoding="utf-8")
        with pytest.raises(DepthError, match="cannot be read as a picture"):
            DepthEstimator(ramp).estimate_file(tmp_path / "panel.png")

    def test_a_missing_model_names_the_fetch_command(self, tmp_path: Path) -> None:
        pytest.importorskip("onnxruntime")
        with pytest.raises(DepthError, match="animkit doctor --fetch depth-anything-v2-small"):
            DepthEstimator.from_cache(lambda: WeightsCache(tmp_path))


@pytest.mark.live_ml
def test_the_real_model_sees_the_floor_nearer_than_the_sky(tmp_path: Path) -> None:
    # Fetches the pinned 99 MB model once into the shared cache when it is not there.
    WeightsCache(weights_dir()).ensure(pinned_model("depth-anything-v2-small"))
    picture = Image.new("RGB", (640, 360), "#a9c8e8")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, 180, 640, 360), fill="#7a9a5a")
    for x in range(-640, 1280, 80):
        draw.line((320, 180, x, 360), fill="#5a7a3a", width=3)
    draw.rectangle((280, 230, 360, 340), fill="#b5562e")
    picture.save(tmp_path / "field.png")

    status = app.main(["depth", str(tmp_path / "field.png"), "--out", str(tmp_path / "d.png")])

    assert status == app.EXIT_OK
    with Image.open(tmp_path / "d.png") as saved:
        depth = np.asarray(saved, np.float32) / 65535
    assert depth.shape == (360, 640)
    assert depth[340:].mean() > depth[:120].mean() + 0.3
