"""The contact sheet drawn by the real ffmpeg from real clips, and judged by its pixels."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest
from dvrkit.testmedia_files import MIN_FREE_BYTES
from dvrkit.testmedia_kinds import KINDS, ClipError
from dvrkit.testmedia_recipe import DEFAULT_FONTS, FontPaths, MissingFontError
from dvrkit.testmedia_sheet import (
    MAX_TILES,
    PICTURE_H,
    PICTURE_W,
    WARNING_COLOUR,
    Grid,
    MadeSheet,
    SheetMaker,
)
from PIL import Image
from testmedia_dataset_docs import DatasetShelf
from testmedia_docs import ClipShelf, leftovers, requires_render, sealed_folder
from testmedia_sheet_docs import (
    ink_pixels,
    label_box,
    picture_box,
    pixels_near,
    read_pixels,
    tile_pixels,
)

ROOMY = 2 * MIN_FREE_BYTES
AI_CLIPS = ["s01.mp4", "s02.mp4", "s03.mp4", "s04.mp4", "s05.mp4", "s06_a1.mp4", "s06_a2.mp4"]
FOOTAGE_CLIPS = ["cam_a01.mp4", "cam_a02.mp4", "cam_b01.mp4", "cam_b02.mp4"]
# What a tile of a tall clip fills, and what the 170x98 clip fills once it is fitted into the box.
FULL_BOX = PICTURE_W * PICTURE_H
WIDE_PICTURE = PICTURE_W * 104
HOSTILE_NAMES = [
    "it's: a,b;[c].mp4",
    "100% %{n} \\ x=y.mp4",
    "ünï cödé клип.mp4",
    "long" + "x" * 120 + ".mp4",
    " lead and trail .mp4",
    "-dash.mp4",
    "[1:v]xstack=inputs=2.mp4",
    "new\nline\ttab.mp4",
]


def draw(folder: Path, target: Path, fonts: FontPaths = DEFAULT_FONTS) -> MadeSheet:
    """A real sheet that does not depend on how full this disk is."""
    return SheetMaker(fonts, free_space=lambda path: ROOMY).make(folder, target)


@pytest.fixture(scope="module")
def shelf(tmp_path_factory: pytest.TempPathFactory) -> DatasetShelf:
    return DatasetShelf(tmp_path_factory.mktemp("sheet-datasets"))


@pytest.fixture(scope="module")
def clips(tmp_path_factory: pytest.TempPathFactory) -> ClipShelf:
    return ClipShelf(tmp_path_factory.mktemp("sheet-clips"))


@pytest.fixture(scope="module")
def ai_sheet(shelf: DatasetShelf, tmp_path_factory: pytest.TempPathFactory) -> MadeSheet:
    return draw(shelf.dataset("ai-batch"), tmp_path_factory.mktemp("ai-sheet") / "sheet.png")


@pytest.fixture(scope="module")
def kinds_folder(clips: ClipShelf, tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("every-kind")
    for kind in KINDS:
        shutil.copy(clips.clip(kind.name), folder / f"{kind.name}.mp4")
    return folder


def copies_of(clip: Path, folder: Path, names: list[str]) -> Path:
    folder.mkdir()
    for name in names:
        shutil.copy(clip, folder / name)
    return folder


@requires_render
class TestTheSheetOfADataset:
    def test_the_file_is_a_png_of_the_size_of_the_grid(self, ai_sheet: MadeSheet) -> None:
        with Image.open(ai_sheet.path) as picture:
            assert (picture.format, picture.size) == ("PNG", (784, 784))
        assert ai_sheet.dimensions == (784, 784)

    def test_the_result_names_the_clips_in_the_order_they_are_drawn(
        self, ai_sheet: MadeSheet
    ) -> None:
        assert ai_sheet.tiles == tuple(AI_CLIPS)

    @pytest.mark.parametrize("index", range(len(AI_CLIPS)))
    def test_every_clip_has_its_picture_in_its_tile(self, ai_sheet: MadeSheet, index: int) -> None:
        tile = tile_pixels(read_pixels(ai_sheet.path), Grid(len(AI_CLIPS)), index)

        assert ink_pixels(picture_box(tile)) >= WIDE_PICTURE - 500

    @pytest.mark.parametrize("index", range(len(AI_CLIPS)))
    def test_every_clip_has_its_label_under_the_picture(
        self, ai_sheet: MadeSheet, index: int
    ) -> None:
        tile = tile_pixels(read_pixels(ai_sheet.path), Grid(len(AI_CLIPS)), index)

        assert ink_pixels(label_box(tile)) > 500

    def test_the_cell_after_the_last_clip_is_empty(self, ai_sheet: MadeSheet) -> None:
        free = tile_pixels(read_pixels(ai_sheet.path), Grid(8), 7)

        assert ink_pixels(free) == 0

    @pytest.mark.parametrize("index", range(len(AI_CLIPS)))
    def test_only_the_cut_off_clip_is_flagged_in_the_warning_colour(
        self, ai_sheet: MadeSheet, index: int
    ) -> None:
        tile = tile_pixels(read_pixels(ai_sheet.path), Grid(len(AI_CLIPS)), index)
        flagged = pixels_near(label_box(tile), WARNING_COLOUR)

        assert (flagged > 50) is (AI_CLIPS[index] == "s06_a1.mp4")

    def test_the_wide_clip_is_fitted_into_the_box_with_background_above_and_below(
        self, ai_sheet: MadeSheet
    ) -> None:
        tile = tile_pixels(read_pixels(ai_sheet.path), Grid(len(AI_CLIPS)), 4)
        picture = picture_box(tile)

        assert ink_pixels(picture[:90]) == 0
        assert ink_pixels(picture[230:]) == 0
        assert ink_pixels(picture[120:210]) == PICTURE_W * 90

    def test_the_pictures_are_the_clips_and_not_one_picture_repeated(
        self, ai_sheet: MadeSheet
    ) -> None:
        pixels = read_pixels(ai_sheet.path)
        means = [
            picture_box(tile_pixels(pixels, Grid(len(AI_CLIPS)), index)).mean(axis=(0, 1))
            for index in (0, 1, 2)
        ]

        assert all(np.abs(means[a] - means[b]).sum() > 30 for a, b in ((0, 1), (1, 2), (0, 2)))

    def test_only_the_sheet_is_left_beside_the_clips(
        self, ai_sheet: MadeSheet, shelf: DatasetShelf
    ) -> None:
        assert leftovers(ai_sheet.path.parent) == ["sheet.png"]
        assert "sheet.png" not in leftovers(shelf.dataset("ai-batch"))


@requires_render
class TestOtherFolders:
    def test_the_footage_dataset_gets_four_tiles_in_one_row(
        self, shelf: DatasetShelf, tmp_path: Path
    ) -> None:
        made = draw(shelf.dataset("footage"), tmp_path / "sheet.png")
        pixels = read_pixels(made.path)

        assert made.tiles == tuple(FOOTAGE_CLIPS)
        assert pixels.shape[:2] == (392, 784)
        assert all(
            ink_pixels(picture_box(tile_pixels(pixels, Grid(4), index))) >= FULL_BOX - 500
            for index in range(4)
        )

    @pytest.mark.parametrize(
        ("count", "size"), [(1, (196, 392)), (2, (392, 392)), (3, (588, 392)), (5, (784, 784))]
    )
    def test_the_sheet_has_the_size_of_the_grid_for_any_count(
        self, clips: ClipShelf, tmp_path: Path, count: int, size: tuple[int, int]
    ) -> None:
        names = [f"c{index}.mp4" for index in range(count)]
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", names)

        made = draw(folder, tmp_path / "sheet.png")

        assert made.dimensions == size
        assert read_pixels(made.path).shape[:2] == (size[1], size[0])

    def test_the_most_a_sheet_shows_still_draws(self, clips: ClipShelf, tmp_path: Path) -> None:
        names = [f"c{index:02d}.mp4" for index in range(MAX_TILES)]
        folder = copies_of(clips.clip("silent"), tmp_path / "set", names)

        made = draw(folder, tmp_path / "sheet.png")

        assert made.dimensions == (784, 3920)
        assert len(made.tiles) == MAX_TILES

    def test_two_clips_that_differ_only_in_name_differ_only_in_the_label(
        self, clips: ClipShelf, tmp_path: Path
    ) -> None:
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", ["a.mp4", "b.mp4"])

        pixels = read_pixels(draw(folder, tmp_path / "sheet.png").path)
        first, second = (tile_pixels(pixels, Grid(2), index) for index in (0, 1))

        assert np.array_equal(picture_box(first), picture_box(second))
        assert not np.array_equal(label_box(first), label_box(second))

    def test_every_kind_has_a_tile_and_the_label_of_a_cut_off_file_stands_out(
        self, kinds_folder: Path, tmp_path: Path
    ) -> None:
        made = draw(kinds_folder, tmp_path / "sheet.png")
        pixels = read_pixels(made.path)
        grid = Grid(len(KINDS))
        flagged = [
            pixels_near(label_box(tile_pixels(pixels, grid, index)), WARNING_COLOUR) > 50
            for index in range(len(KINDS))
        ]

        assert made.tiles == tuple(sorted(f"{kind.name}.mp4" for kind in KINDS))
        assert made.dimensions == (784, 1176)
        assert [name for name, hit in zip(made.tiles, flagged, strict=True) if hit] == [
            "damaged.mp4"
        ]
        assert all(
            ink_pixels(picture_box(tile_pixels(pixels, grid, index))) > 10000
            for index in range(len(KINDS))
        )

    def test_names_full_of_special_characters_are_drawn_without_breaking_the_graph(
        self, clips: ClipShelf, tmp_path: Path
    ) -> None:
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", HOSTILE_NAMES)

        made = draw(folder, tmp_path / "sheet.png")
        pixels = read_pixels(made.path)

        assert sorted(made.tiles) == sorted(HOSTILE_NAMES)
        assert all(
            ink_pixels(label_box(tile_pixels(pixels, Grid(len(HOSTILE_NAMES)), index))) > 500
            for index in range(len(HOSTILE_NAMES))
        )

    def test_a_clip_in_a_folder_with_special_characters_is_found_and_drawn(
        self, clips: ClipShelf, tmp_path: Path
    ) -> None:
        folder = copies_of(
            clips.clip("plain-24n1"), tmp_path / "it's: a,b;[c] 100% %{n}", ["a.mp4"]
        )

        assert draw(folder, tmp_path / "sheet.png").tiles == ("a.mp4",)

    def test_the_same_folder_gives_the_same_bytes_twice(
        self, shelf: DatasetShelf, tmp_path: Path
    ) -> None:
        first = draw(shelf.dataset("ai-batch"), tmp_path / "one.png")
        second = draw(shelf.dataset("ai-batch"), tmp_path / "two.png")

        assert first.sha256 == second.sha256
        assert first.path.read_bytes() == second.path.read_bytes()

    def test_a_relative_path_to_a_folder_whose_clips_look_like_options_works(
        self, clips: ClipShelf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        copies_of(clips.clip("plain-24n1"), tmp_path / "set", ["-dash.mp4"])
        monkeypatch.chdir(tmp_path / "set")

        made = draw(Path("."), Path("-sheet.png"))

        assert made.path.name == "-sheet.png"
        assert (tmp_path / "set" / "-sheet.png").is_file()


@requires_render
class TestFailingForReal:
    def test_a_clip_that_is_no_video_is_named_and_no_sheet_is_made(
        self, clips: ClipShelf, tmp_path: Path
    ) -> None:
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", ["good.mp4"])
        (folder / "bad.mp4").write_text("this is not a video")

        with pytest.raises(ClipError, match=r"ffprobe could not read bad\.mp4"):
            draw(folder, tmp_path / "sheet.png")

        assert leftovers(tmp_path) == ["set"]

    def test_an_empty_clip_is_named_too(self, clips: ClipShelf, tmp_path: Path) -> None:
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", ["good.mp4"])
        (folder / "empty.mp4").write_bytes(b"")

        with pytest.raises(ClipError, match=r"ffprobe could not read empty\.mp4"):
            draw(folder, tmp_path / "sheet.png")

    def test_a_folder_ffmpeg_cannot_write_into_fails_cleanly(
        self, clips: ClipShelf, tmp_path: Path
    ) -> None:
        folder = copies_of(clips.clip("plain-24n1"), tmp_path / "set", ["a.mp4"])

        with sealed_folder(tmp_path / "sealed") as sealed:
            with pytest.raises(ClipError, match=r"ffmpeg could not draw sheet\.png"):
                draw(folder, sealed / "sheet.png")

            assert leftovers(sealed) == []

    def test_an_existing_sheet_survives_a_second_attempt_byte_for_byte(
        self, shelf: DatasetShelf, tmp_path: Path
    ) -> None:
        first = draw(shelf.dataset("footage"), tmp_path / "sheet.png")
        before = first.path.read_bytes()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            draw(shelf.dataset("ai-batch"), tmp_path / "sheet.png")

        assert first.path.read_bytes() == before
        assert leftovers(tmp_path) == ["sheet.png"]

    def test_a_missing_font_stops_before_anything_is_read(
        self, shelf: DatasetShelf, tmp_path: Path
    ) -> None:
        fonts = FontPaths(tmp_path / "bold.ttf", DEFAULT_FONTS.regular)

        with pytest.raises(MissingFontError):
            draw(shelf.dataset("ai-batch"), tmp_path / "sheet.png", fonts)

        assert leftovers(tmp_path) == []
