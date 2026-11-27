"""Panel split: mask steps, layers peeled from plates, the depth guide and the scene skeleton."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from animkit import app
from animkit.depth import DepthEstimator
from animkit.panel import (
    PanelError,
    PanelSplitter,
    SplitRequest,
    box_count,
    dilate,
    erode,
    labels,
    without_specks,
)
from animkit.scene import SceneReader
from numpy.typing import NDArray
from PIL import Image, ImageDraw

SIZE = (240, 160)
SKY = (120, 170, 220)
HILL = (90, 140, 70)
TREE = (60, 40, 30)
FOX = (220, 110, 30)


def near_below(pixels: NDArray[np.float32]) -> NDArray[np.float32]:
    """A stand-in network: what is lower in the picture is nearer, as on open ground."""
    _, _, height, width = pixels.shape
    rows = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    return np.broadcast_to(rows, (height, width))[None].astype(np.float32)


def draw(path: Path, tree: bool, fox: bool) -> Path:
    picture = Image.new("RGB", SIZE, SKY)
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 90, 240, 160), fill=HILL)
    if tree:
        pen.rectangle((40, 30, 70, 120), fill=TREE)
    if fox:
        pen.ellipse((140, 110, 190, 150), fill=FOX)
    picture.save(path)
    return path


@pytest.fixture
def panel(tmp_path: Path) -> SplitRequest:
    """A panel with a fox before a tree, a plate without the fox, and one without either."""
    return SplitRequest(
        panel=draw(tmp_path / "panel.png", tree=True, fox=True),
        plates=(
            draw(tmp_path / "no_fox.png", True, False),
            draw(tmp_path / "bare.png", False, False),
        ),
        out=tmp_path / "split",
    )


def alpha(path: Path) -> NDArray[np.uint8]:
    with Image.open(path) as picture:
        return np.asarray(picture.getchannel("A"))


class TestMaskSteps:
    def test_box_count_counts_the_square_around_each_pixel(self) -> None:
        mask = np.zeros((5, 5), bool)
        mask[2, 2] = mask[0, 0] = True
        counts = box_count(mask, 1)
        assert (counts[1, 1], counts[2, 2], counts[4, 4], counts[3, 0]) == (2, 1, 0, 0)

    def test_dilate_then_erode_restores_a_block(self) -> None:
        mask = np.zeros((20, 20), bool)
        mask[5:12, 6:14] = True
        assert dilate(mask, 2).sum() == 11 * 12
        assert np.array_equal(erode(dilate(mask, 2), 2), mask)

    def test_labels_tell_apart_components_that_only_touch_at_a_corner(self) -> None:
        mask = np.array([[1, 1, 0], [0, 0, 1], [0, 1, 1]], bool)
        lab = labels(mask)
        assert len(set(lab[mask].tolist())) == 2
        assert lab[0, 0] == lab[0, 1] != lab[2, 2]

    def test_a_speck_goes_and_a_body_stays(self) -> None:
        mask = np.zeros((200, 200), bool)
        mask[20:80, 20:80] = True
        mask[150:154, 150:154] = True
        kept = without_specks(mask)
        assert kept[20:80, 20:80].all()
        assert not kept[150:154, 150:154].any()


class TestSplit:
    def test_each_plate_peels_one_layer_nearest_first(self, panel: SplitRequest) -> None:
        layers = PanelSplitter(None).split(panel)

        assert [layer.file for layer in layers] == [
            "layers/layer1.png", "layers/layer2.png", "layers/background.png"
        ]  # fmt: skip
        fox, tree, back = (alpha(panel.out / layer.file) for layer in layers)
        assert (fox[130, 165], fox[60, 55], fox[20, 120]) == (255, 0, 0)
        assert (tree[60, 55], tree[130, 165]) == (255, 0)
        assert back.min() == 255

    def test_the_background_takes_the_plate_only_inside_the_holes(
        self, panel: SplitRequest, tmp_path: Path
    ) -> None:
        # The bare plate's sky is redrawn a little off, as an edit model does; unused outside holes.
        picture = Image.open(panel.plates[1]).convert("RGB")
        ImageDraw.Draw(picture).rectangle((150, 0, 240, 40), fill=(130, 175, 225))
        picture.save(panel.plates[1])

        PanelSplitter(None).split(panel)

        with Image.open(panel.out / "layers/background.png") as saved:
            back = np.asarray(saved.convert("RGB"))
        assert tuple(back[20, 220]) == SKY
        assert tuple(back[60, 55]) == SKY

    def test_the_skeleton_renders_far_to_near_with_a_push_in(self, panel: SplitRequest) -> None:
        PanelSplitter(None).split(panel)

        scene = SceneReader().read(panel.out / "scene.json")
        assert scene.size == SIZE
        depths = [part.depth or 0.0 for part in scene.parts]
        assert depths == sorted(depths, reverse=True)
        assert depths[-1] == 1.0
        camera = json.loads((panel.out / "scene.json").read_text())["tracks"][0]
        assert (camera["part"], camera["prop"], camera["keys"][-1]["v"]) == ("camera", "z", 0.15)

    def test_depth_sets_the_layer_distances_and_cuts_the_background_into_planes(
        self, panel: SplitRequest
    ) -> None:
        layers = PanelSplitter(DepthEstimator(near_below)).split(panel)

        assert [layer.file for layer in layers][-2:] == [
            "layers/background2.png", "layers/background1.png"
        ]  # fmt: skip
        assert [layer.depth for layer in layers] == sorted(layer.depth for layer in layers)
        assert layers[0].depth == 1.0
        near_band = alpha(panel.out / "layers/background2.png")
        assert (near_band[155, 120], near_band[5, 120]) == (255, 0)

    def test_depth_takes_in_the_part_of_an_object_coloured_like_its_fill(
        self, panel: SplitRequest
    ) -> None:
        # The fox's lower half matches the hill, so only depth tells it from the ground behind.
        for path in (panel.panel,):
            picture = Image.open(path).convert("RGB")
            ImageDraw.Draw(picture).rectangle((140, 131, 190, 150), fill=HILL)
            picture.save(path)

        def fox_near(pixels: NDArray[np.float32]) -> NDArray[np.float32]:
            _, _, height, width = pixels.shape
            depth = np.zeros((height, width), np.float32)
            depth[
                int(height * 0.69) : int(height * 0.94), int(width * 0.58) : int(width * 0.79)
            ] = 1
            return depth[None]

        layers = PanelSplitter(DepthEstimator(fox_near)).split(panel)

        fox = alpha(panel.out / layers[0].file)
        assert fox[120, 165] == 255
        assert fox[142, 165] == 255


class TestRefusals:
    def test_a_plate_that_removes_nothing_is_named(self, panel: SplitRequest) -> None:
        request = SplitRequest(panel.panel, (panel.panel,), panel.out)
        with pytest.raises(
            PanelError, match=r"panel\.png differs from the picture before it nowhere"
        ):
            PanelSplitter(None).split(request)

    def test_a_plate_of_another_size_is_refused(self, panel: SplitRequest, tmp_path: Path) -> None:
        Image.new("RGB", (100, 100)).save(tmp_path / "small.png")
        request = SplitRequest(panel.panel, (tmp_path / "small.png",), panel.out)
        with pytest.raises(PanelError, match=r"small\.png is 100x100, the panel 240x160"):
            PanelSplitter(None).split(request)

    def test_a_folder_with_files_is_never_written_into(self, panel: SplitRequest) -> None:
        panel.out.mkdir()
        (panel.out / "scene.json").write_text("kept", encoding="utf-8")
        with pytest.raises(PanelError, match="is not empty"):
            PanelSplitter(None).split(panel)
        assert (panel.out / "scene.json").read_text(encoding="utf-8") == "kept"

    @pytest.mark.parametrize(
        ("plates", "planes", "match"), [(0, 2, "1 to 4 plates"), (1, 5, "planes")]
    )
    def test_counts_out_of_range_are_refused(
        self, panel: SplitRequest, plates: int, planes: int, match: str
    ) -> None:
        request = SplitRequest(panel.panel, panel.plates[:plates], panel.out, planes)
        with pytest.raises(PanelError, match=match):
            PanelSplitter(None).split(request)


class TestCommandLine:
    def test_flat_split_prints_each_layer_and_its_depth(self, panel: SplitRequest) -> None:
        argv = ["panel", "split", str(panel.panel), "--plate", str(panel.plates[0]), "--plate",
                str(panel.plates[1]), "--out", str(panel.out), "--flat"]  # fmt: skip
        out = io.StringIO()
        assert app.main(argv, out) == app.EXIT_OK
        lines = out.getvalue().splitlines()
        assert lines[0].startswith("layers/layer1.png: depth 1, ")
        assert lines[1].startswith("layers/layer2.png: depth 1.5, ")
        assert lines[2].startswith("layers/background.png: depth 2.5, 100.0% of the frame")
        assert lines[3].endswith("scene.json: the scene, far to near, with a push in")
