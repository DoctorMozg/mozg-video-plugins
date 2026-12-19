"""Importing raster art: PSD groups and layers, PNG folders, traced paths and joint pivots."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import animkit
import numpy as np
import pytest
from animkit import app
from animkit.errors import AnimError
from animkit.importer import ImportOptions
from animkit.raster import ChromaKey, Palette, PngImporter, PsdImporter, joint, trace
from animkit.rig import RigChecker, markup_box
from animkit.scene import SceneReader
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group, PixelLayer

INK = (45, 49, 66, 255)
SLATE = (79, 93, 117, 255)


def block(width: int, height: int, colour: tuple[int, int, int, int] = INK) -> Image.Image:
    return Image.new("RGBA", (width, height), colour)


@pytest.fixture
def psd_file(tmp_path: Path) -> Path:
    """A ground layer, a body group holding an arm that overlaps it, blinking eyes and a sketch."""
    psd = PSDImage.new("RGBA", (200, 120))
    PixelLayer.frompil(block(200, 10, (216, 207, 192, 255)), psd, "Ground", top=110, left=0)
    body = Group.new(psd, "+Body")
    PixelLayer.frompil(block(40, 60, SLATE), body, "torso", top=40, left=80)
    arm = Group.new(body, "Arm")
    PixelLayer.frompil(block(50, 10), arm, "arm", top=45, left=110)
    eyes = Group.new(body, "eyes_swaps")
    PixelLayer.frompil(block(12, 12, (255, 255, 255, 255)), eyes, "open", top=50, left=90)
    PixelLayer.frompil(block(12, 2), eyes, "eyes_closed", top=55, left=90)
    sketch = PixelLayer.frompil(block(10, 10, (255, 0, 0, 255)), psd, "Sketch", top=0, left=0)
    sketch.visible = False
    path = tmp_path / "puppet.psd"
    psd.save(path)
    return path


def parts_of(scene: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {part["id"]: part for part in scene["parts"]}


class TestPsd:
    def test_import_in_a_fresh_process(self, psd_file: Path, tmp_path: Path) -> None:
        out = tmp_path / "imported.json"
        subprocess.run(
            [sys.executable, "-m", "animkit", "import", str(psd_file), "--out", str(out)],
            cwd=Path(animkit.__file__).parents[1],
            check=True,
            timeout=30,
        )
        assert list(parts_of(json.loads(out.read_text()))) == ["ground", "body", "arm", "eyes"]

    def test_groups_and_top_layers_become_parts_in_paint_order(self, psd_file: Path) -> None:
        parts = parts_of(PsdImporter().scene(psd_file, ImportOptions()))
        assert list(parts) == ["ground", "body", "arm", "eyes"]
        assert [parts[name]["parent"] for name in parts] == [None, None, "body", "body"]

    def test_a_child_pivots_on_the_pixels_it_shares_with_its_parent(self, psd_file: Path) -> None:
        parts = parts_of(PsdImporter().scene(psd_file, ImportOptions()))
        assert parts["arm"]["pivot"] == [115, 50]
        assert parts["ground"]["pivot"] == [100, 115]

    def test_a_pivot_layer_wins_over_the_overlap(self, psd_file: Path) -> None:
        psd = PSDImage.open(psd_file)
        arm = next(layer for layer in psd.descendants() if layer.name == "Arm")
        assert isinstance(arm, Group)
        PixelLayer.frompil(block(2, 2), arm, "pivot", top=49, left=111)
        psd.save(psd_file)
        assert parts_of(PsdImporter().scene(psd_file, ImportOptions()))["arm"]["pivot"] == [112, 50]

    def test_a_swaps_group_gives_named_drawings(self, psd_file: Path) -> None:
        eyes = parts_of(PsdImporter().scene(psd_file, ImportOptions()))["eyes"]
        assert list(eyes["swaps"]) == ["open", "closed"]
        assert "art" not in eyes

    def test_the_traced_puppet_reads_and_its_rig_is_sound(self, psd_file: Path) -> None:
        scene = SceneReader().parse(PsdImporter().scene(psd_file, ImportOptions()))
        assert scene.size == (200, 120)
        assert [f.line() for f in RigChecker().findings(scene)] == []

    def test_a_file_that_is_not_psd_is_refused(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.psd"
        bad.write_text("not a psd")
        with pytest.raises(AnimError, match="cannot be read as PSD"):
            PsdImporter().scene(bad, ImportOptions())


class TestTraceAndJoint:
    def test_traced_paths_sit_where_the_pixels_were_on_the_page(self) -> None:
        art = trace(block(10, 10, SLATE), (5, 7))
        assert markup_box(art) == (5, 7, 15, 17)
        assert 'fill="#4f5d75"' in art

    def test_soft_alpha_is_left_out(self) -> None:
        assert trace(block(10, 10, (45, 49, 66, 60)), (0, 0)) == ""

    def test_parts_that_do_not_touch_have_no_joint(self) -> None:
        child, parent = np.zeros((4, 4), dtype=np.bool_), np.zeros((4, 4), dtype=np.bool_)
        child[0, 0], parent[3, 3] = True, True
        assert joint(child, parent) is None

    def test_a_sheet_reaching_deep_into_the_parent_pivots_at_the_joint(self) -> None:
        # The arm hangs from row 100; its sheet also holds a torso fragment 150 rows deep.
        parent = np.zeros((400, 100), dtype=np.bool_)
        parent[100:400, :] = True
        child = np.zeros_like(parent)
        child[0:250, 40:60] = True
        x, y = joint(child, parent) or (0, 0)
        # Rows 100..139 are within the 40 px extension of the exposed art's edge.
        assert (x, y) == (50, 120)

    def test_a_part_inside_its_parent_pivots_at_the_whole_overlap(self) -> None:
        parent = np.ones((100, 100), dtype=np.bool_)
        child = np.zeros_like(parent)
        child[10:30, 10:30] = True
        assert joint(child, parent) == (20, 20)


@pytest.fixture
def png_folder(tmp_path: Path) -> Path:
    """Two parts named with an order prefix and a mouth with two drawings, on one 64x48 page."""
    folder = tmp_path / "parts"
    (folder / "mouth_swaps").mkdir(parents=True)
    for name, box in (("02_head", (20, 4, 44, 28)), ("01_body", (16, 24, 48, 46))):
        page = block(64, 48, (0, 0, 0, 0))
        page.paste(block(box[2] - box[0], box[3] - box[1]), box[:2])
        page.save(folder / f"{name}.png")
    for name in ("A", "B"):
        page = block(64, 48, (0, 0, 0, 0))
        page.paste(block(8, 2 if name == "A" else 6), (28, 18))
        page.save(folder / "mouth_swaps" / f"{name}.png")
    return folder


class TestPng:
    def test_a_folder_gives_a_part_per_file_and_drawings_per_swaps_folder(
        self, png_folder: Path
    ) -> None:
        scene = PngImporter().scene(png_folder, ImportOptions())
        parts = parts_of(scene)
        assert list(parts) == ["body", "head", "mouth"]
        assert list(parts["mouth"]["swaps"]) == ["A", "B"]
        assert scene["size"] == [64, 48]

    def test_a_named_parent_gives_the_joint_where_the_parts_overlap(self, png_folder: Path) -> None:
        importer = PngImporter({"head": "body", "mouth": "head"})
        parts = parts_of(importer.scene(png_folder, ImportOptions()))
        assert (parts["head"]["parent"], parts["mouth"]["parent"]) == ("body", "head")
        # Head (20..44, 4..28) overlaps body (16..48, 24..46) in rows 24..28.
        assert parts["head"]["pivot"] == [32, 26]
        assert parts["body"]["pivot"] == [32, 35]

    def test_a_parent_naming_no_part_is_refused(self, png_folder: Path) -> None:
        with pytest.raises(AnimError, match="has no part hat; its parts are body, head, mouth"):
            PngImporter({"hat": "head"}).scene(png_folder, ImportOptions())

    def test_files_of_different_sizes_are_refused(self, png_folder: Path) -> None:
        block(10, 10).save(png_folder / "03_hat.png")
        with pytest.raises(AnimError, match="the PNG files differ in size"):
            PngImporter().scene(png_folder, ImportOptions())


GREEN = (0, 255, 0, 255)


@pytest.fixture
def keyed_sheets(tmp_path: Path) -> Path:
    """Body and head painted on a flat green page, as an image model draws a part sheet; the
    green is dithered by a few levels and each part has a one-pixel rim blended with the key."""
    folder = tmp_path / "sheets"
    folder.mkdir()
    for name, box in (("01_body", (16, 24, 48, 46)), ("02_head", (20, 4, 44, 28))):
        page = block(64, 48, GREEN)
        page.putpixel((2, 2), (6, 250, 3, 255))
        x0, y0, x1, y1 = box
        page.paste(block(x1 - x0 + 2, y1 - y0 + 2, (22, 152, 33, 255)), (x0 - 1, y0 - 1))
        page.paste(block(x1 - x0, y1 - y0), (x0, y0))
        page.save(folder / f"{name}.png")
    return folder


class TestChromaKey:
    def test_the_key_and_its_rim_clear_and_the_part_keeps_its_box(self, keyed_sheets: Path) -> None:
        importer = PngImporter({"head": "body"}, ChromaKey.parse("#00ff00"))
        parts = parts_of(importer.scene(keyed_sheets, ImportOptions()))
        body = markup_box(parts["body"]["art"])
        assert body is not None
        assert body == (16, 24, 48, 46)
        assert "#16" not in parts["body"]["art"].lower()
        assert parts["head"]["pivot"] == [32, 26]

    def test_an_outline_tinted_by_the_key_turns_dark_and_other_colours_stay(self) -> None:
        page = block(10, 10, GREEN)
        page.paste(block(6, 6, (19, 77, 5, 255)), (1, 1))
        page.paste(block(2, 2, (240, 120, 30, 255)), (4, 4))
        keyed = np.asarray(ChromaKey.parse("#00ff00").apply(page))
        assert tuple(keyed[4, 4]) == (240, 120, 30, 255)
        assert tuple(keyed[2, 2]) == (19, 19, 5, 255)

    def test_without_the_key_the_page_is_one_solid_part(self, keyed_sheets: Path) -> None:
        parts = parts_of(PngImporter().scene(keyed_sheets, ImportOptions()))
        body = markup_box(parts["body"]["art"])
        assert body is not None
        assert body == (0, 0, 64, 48)

    @staticmethod
    def noisy_ground(colour: tuple[int, int, int], spread: int) -> Image.Image:
        rng = np.random.default_rng(7)
        pixels = np.clip(rng.integers(-spread, spread + 1, (40, 40, 3)) + colour, 0, 255)
        page = Image.fromarray(pixels.astype(np.uint8), "RGB").convert("RGBA")
        page.paste(block(12, 12), (14, 14))
        return page

    def test_a_ground_that_drifted_off_the_key_with_noise_clears_whole(self) -> None:
        page = self.noisy_ground((7, 215, 41), 15)
        alpha = np.asarray(ChromaKey.parse("#00ff00").apply(page))[:, :, 3]
        assert int((alpha > 0).sum()) == 10 * 10
        assert (alpha[15:25, 15:25] == 255).all()

    def test_a_ground_far_from_the_key_is_refused_with_its_measured_colour(self) -> None:
        page = self.noisy_ground((120, 120, 120), 0)
        with pytest.raises(AnimError, match=r"ground measures \(120, 120, 120\).*#00ff00"):
            ChromaKey.parse("#00ff00").apply(page)

    def test_a_border_of_two_greens_with_no_pixel_near_its_median_still_keys(self) -> None:
        rows, columns = np.indices((40, 40))
        greens = np.where(((rows + columns) % 2 == 0)[..., None], (0, 255, 0), (0, 130, 0))
        page = Image.fromarray(greens.astype(np.uint8), "RGB").convert("RGBA")
        page.paste(block(12, 12), (14, 14))
        alpha = np.asarray(ChromaKey.parse("#00ff00").apply(page))[:, :, 3]
        assert (alpha[15:25, 15:25] == 255).all()

    def test_a_part_touching_the_border_does_not_move_the_ground(self) -> None:
        page = block(40, 40, GREEN)
        page.paste(block(40, 12), (0, 0))
        alpha = np.asarray(ChromaKey.parse("#00ff00").apply(page))[:, :, 3]
        # The page edge is not eroded, so rows 0 to 10 of the 12 painted rows stay.
        assert int((alpha > 0).sum()) == 40 * 11

    @pytest.mark.parametrize("text", ["green", "#0f0", "#00ff0g"])
    def test_a_key_that_is_not_a_six_digit_colour_is_refused(self, text: str) -> None:
        with pytest.raises(AnimError, match="a key is a colour such as #00ff00"):
            ChromaKey.parse(text)


@pytest.fixture
def dithered_sheet(tmp_path: Path) -> Path:
    """One part drawn as an image model draws it: an ink outline and an orange fill, each
    scattered over a few levels, so a plain trace keeps many near colours."""
    rng = np.random.default_rng(7)
    page = np.zeros((48, 64, 4), dtype=np.int32)
    page[:, :] = GREEN
    page[8:40, 8:56] = INK
    page[12:36, 12:52] = (250, 116, 31, 255)
    page[8:40, 8:56, :3] += rng.integers(-9, 10, size=(32, 48, 3))
    folder = tmp_path / "dithered"
    folder.mkdir()
    Image.fromarray(np.clip(page, 0, 255).astype(np.uint8), "RGBA").save(folder / "body.png")
    return folder


class TestPalette:
    PALETTE = "#2d3142,#fa741f,#fff"

    def test_every_traced_fill_is_a_palette_colour_and_the_rig_check_passes(
        self, dithered_sheet: Path
    ) -> None:
        importer = PngImporter(key=ChromaKey.parse("#00ff00"), palette=Palette.parse(self.PALETTE))
        scene = importer.scene(dithered_sheet, ImportOptions())
        fills = set(re.findall(r'fill="(#[0-9a-f]{6})"', parts_of(scene)["body"]["art"]))
        assert fills == {"#2d3142", "#fa741f"}
        assert RigChecker(self.PALETTE.split(",")).findings(SceneReader().parse(scene)) == []

    def test_without_a_palette_the_traced_averages_fail_the_rig_check(
        self, dithered_sheet: Path
    ) -> None:
        scene = PngImporter(key=ChromaKey.parse("#00ff00")).scene(dithered_sheet, ImportOptions())
        findings = RigChecker(self.PALETTE.split(",")).findings(SceneReader().parse(scene))
        assert [finding.part for finding in findings] == ["body"]

    def test_a_fill_the_tracer_averaged_from_two_colours_snaps_back(self) -> None:
        # Two-pixel stripes of two palette colours trace as one averaged fill, #1a0c02.
        page = np.zeros((40, 40, 4), dtype=np.uint8)
        page[:, :] = (250, 116, 31, 255)
        for x in range(4, 36):
            page[4:36, x] = (11, 11, 0, 255) if (x // 2) % 2 else (41, 13, 4, 255)
        image = Image.fromarray(page, "RGBA")
        palette = Palette.parse("#0b0b00,#290d04,#fa741f")
        assert "#1a0c02" in trace(image, (0, 0))
        fills = set(re.findall(r'fill="(#[0-9a-f]{6})"', trace(image, (0, 0), palette)))
        assert fills <= {"#0b0b00", "#290d04", "#fa741f"}

    def test_a_muted_shade_takes_the_ink_or_paper_it_looks_like_not_the_red(self) -> None:
        # Pinkish grey under an ink drawing's eyes is nearer #ff3b30 than ink or paper in RGB.
        palette = Palette.parse("#08070a,#f5efe7,#ff3b30")
        shades = np.array([[(160, 112, 112), (190, 150, 150), (230, 60, 50)]], dtype=np.uint8)
        assert palette.indices(shades).tolist() == [[1, 1, 2]]

    def test_hatching_one_pixel_wide_survives_the_trace(self) -> None:
        page = np.zeros((40, 60, 4), dtype=np.uint8)
        page[:, :] = (245, 239, 231, 255)
        for x in range(10, 50, 4):
            page[8:32, x] = (8, 7, 10, 255)
        traced = trace(Image.fromarray(page, "RGBA"), (0, 0), Palette.parse("#08070a,#f5efe7"))
        assert traced.count('fill="#08070a"') == 10

    @pytest.mark.parametrize(
        ("text", "message"),
        [(" , ", "a palette lists colours"), ("#2d3142,orange", "written #rgb or #rrggbb")],
        ids=["empty", "named"],
    )
    def test_a_palette_that_is_not_hex_colours_is_refused(self, text: str, message: str) -> None:
        with pytest.raises(AnimError, match=message):
            Palette.parse(text)


class TestCommand:
    def test_a_psd_is_imported_by_its_suffix(self, psd_file: Path, tmp_path: Path) -> None:
        out = tmp_path / "puppet.json"
        printed = io.StringIO()
        assert app.main(["import", str(psd_file), "--out", str(out)], printed, io.StringIO()) == 0
        assert len(json.loads(out.read_text())["parts"]) == 4
        assert "4 part(s)" in printed.getvalue()

    def test_a_missing_tracer_names_the_install_line(
        self, psd_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The tracer looks uninstalled, and the importer module is loaded afresh to find that out.
        monkeypatch.setitem(sys.modules, "vtracer", None)
        monkeypatch.delitem(sys.modules, "animkit.raster")
        monkeypatch.delattr(animkit, "raster")
        err = io.StringIO()
        argv = ["import", str(psd_file), "--out", str(tmp_path / "p.json")]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "PSD import needs vtracer: python3 -m pip install psd-tools" in err.getvalue()

    @pytest.mark.parametrize(
        ("flag", "message"),
        [("head", "--parent takes CHILD=PARENT"), ("head=body", "--parent is for PNG parts")],
        ids=["shape", "psd"],
    )
    def test_a_parent_flag_is_checked(
        self, psd_file: Path, tmp_path: Path, flag: str, message: str
    ) -> None:
        err = io.StringIO()
        argv = ["import", str(psd_file), "--out", str(tmp_path / "p.json"), "--parent", flag]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert message in err.getvalue()

    def test_a_png_folder_is_hung_by_its_parent_flags(
        self, png_folder: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "parts.json"
        argv = ["import", str(png_folder), "--out", str(out), "--parent", "head=body"]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK
        assert parts_of(json.loads(out.read_text()))["head"]["parent"] == "body"

    def test_a_key_is_for_png_sheets_only(self, psd_file: Path, tmp_path: Path) -> None:
        err = io.StringIO()
        argv = ["import", str(psd_file), "--out", str(tmp_path / "p.json"), "--key", "#00ff00"]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "--key is for PNG part sheets" in err.getvalue()

    def test_a_palette_is_for_png_sheets_only(self, psd_file: Path, tmp_path: Path) -> None:
        err = io.StringIO()
        argv = ["import", str(psd_file), "--out", str(tmp_path / "p.json"), "--palette", "#fff"]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "--palette is for PNG part sheets" in err.getvalue()

    def test_a_palette_flag_flattens_the_imported_colours(
        self, dithered_sheet: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "flat.json"
        argv = ["import", str(dithered_sheet), "--out", str(out), "--key", "#00ff00"]
        argv += ["--palette", "#2d3142,#fa741f"]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK
        assert app.main(["rig", "check", str(out), "--palette", "#2d3142,#fa741f"]) == app.EXIT_OK

    def test_a_keyed_folder_imports_by_its_flags(self, keyed_sheets: Path, tmp_path: Path) -> None:
        out = tmp_path / "keyed.json"
        argv = ["import", str(keyed_sheets), "--out", str(out), "--key", "#00FF00"]
        argv += ["--parent", "head=body"]
        assert app.main(argv, io.StringIO(), io.StringIO()) == app.EXIT_OK
        assert parts_of(json.loads(out.read_text()))["head"]["pivot"] == [32, 26]

    def test_an_unknown_kind_of_art_is_refused(self, tmp_path: Path) -> None:
        art = tmp_path / "art.gif"
        art.write_bytes(b"GIF89a")
        err = io.StringIO()
        argv = ["import", str(art), "--out", str(tmp_path / "p.json")]
        assert app.main(argv, io.StringIO(), err) == app.EXIT_FAILED
        assert "import reads .svg, .psd, .png or a folder" in err.getvalue()
