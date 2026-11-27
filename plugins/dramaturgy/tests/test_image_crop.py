"""The ffmpeg and ffprobe calls of the crop, run on pictures made in the test."""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path

import pytest
from dramakit.cli import EXIT_OK, CommandLine
from dramakit.errors import DramaError
from dramakit.faces_cli import faces_command
from dramakit.image_crop import FFMPEG_TOOLS, ffmpeg_crop, ffprobe_size
from dramakit.panel_grid import Box, PixelSize
from faces_docs import (
    GRID,
    PLATES,
    ROW_OF_VIEWS,
    SHEET_FILE,
    SHEET_ID,
    SHEET_SIZE,
    STUB,
    WriteSheet,
    crop_arguments,
    panel_colour,
    sheet_png,
)
from faces_docs import write_sheet as write_sheet  # the fixture
from seal_docs import write_whole as write_whole  # the fixture used by write_sheet

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are not installed",
)


RGB = ["-pix_fmt", "rgb24", "-"]


@pytest.fixture
def sheet(tmp_path: Path) -> Path:
    path = tmp_path / "sheet.png"
    path.write_bytes(sheet_png(SHEET_SIZE, 2, 4))
    return path


def centre_colour(picture: Path) -> tuple[int, int, int]:
    """The colour of the middle pixel, as ffmpeg decodes it."""
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(picture), "-vf", "scale=1:1", "-f", "rawvideo", *RGB],
        capture_output=True,
        check=True,
    )
    return done.stdout[0], done.stdout[1], done.stdout[2]


class TestMeasuring:
    def test_the_size_is_the_width_and_height_of_the_picture(self, sheet: Path) -> None:
        assert ffprobe_size(sheet) == SHEET_SIZE

    def test_a_file_that_is_no_picture_is_refused_with_the_word_of_the_tool(
        self, tmp_path: Path
    ) -> None:
        text = tmp_path / "notes.png"
        text.write_text("not a picture")

        with pytest.raises(DramaError, match="gave no size"):
            ffprobe_size(text)

    def test_a_missing_file_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(DramaError, match="ffprobe failed with exit code 1"):
            ffprobe_size(tmp_path / "missing.png")


class TestCutting:
    def test_the_box_is_cut_out_at_its_size(self, sheet: Path, tmp_path: Path) -> None:
        target = tmp_path / "crop.png"

        ffmpeg_crop(sheet, Box(2, 2, 196, 196), target)

        assert ffprobe_size(target) == PixelSize(196, 196)

    @pytest.mark.parametrize("panel", [0, 3, 5, 7])
    def test_the_pixels_are_those_of_the_panel_the_box_lies_on(
        self, sheet: Path, tmp_path: Path, panel: int
    ) -> None:
        row, col = divmod(panel, 4)
        target = tmp_path / "crop.png"

        ffmpeg_crop(sheet, Box(col * 200 + 2, row * 200 + 2, 196, 196), target)

        assert centre_colour(target) == panel_colour(panel)

    def test_a_file_that_exists_is_never_replaced_and_the_refusal_says_so(
        self, sheet: Path, tmp_path: Path
    ) -> None:
        target = tmp_path / "crop.png"
        target.write_bytes(b"keep me")

        with pytest.raises(DramaError, match="exists, and a crop never replaces a file"):
            ffmpeg_crop(sheet, Box(0, 0, 50, 50), target)

        assert target.read_bytes() == b"keep me"

    def test_a_box_wider_than_the_picture_is_refused_and_leaves_no_file(
        self, sheet: Path, tmp_path: Path
    ) -> None:
        target = tmp_path / "crop.png"

        with pytest.raises(DramaError, match="ffmpeg failed with exit code"):
            ffmpeg_crop(sheet, Box(0, 0, SHEET_SIZE.width + 100, 100), target)

        assert not target.exists()

    def test_the_metadata_of_the_sheet_does_not_reach_the_crop(self, tmp_path: Path) -> None:
        sheet = tmp_path / "tagged.png"
        sheet.write_bytes(sheet_png(SHEET_SIZE, 2, 4, note="gps=48.85,2.35"))
        target = tmp_path / "crop.png"

        ffmpeg_crop(sheet, Box(0, 0, 100, 100), target)

        assert b"gps=48.85" in sheet.read_bytes()
        assert b"gps=48.85" not in target.read_bytes()

    def test_a_name_with_a_percent_sign_is_written_as_it_stands(
        self, sheet: Path, tmp_path: Path
    ) -> None:
        target = tmp_path / "100%d-front.png"

        ffmpeg_crop(sheet, Box(0, 0, 100, 100), target)

        assert target.is_file()

    def test_without_the_program_the_refusal_names_it(
        self, sheet: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))

        with pytest.raises(DramaError, match="ffmpeg is not on the PATH"):
            ffmpeg_crop(sheet, Box(0, 0, 100, 100), tmp_path / "crop.png")


class TestTheWholeCommandOnARealSheet:
    def test_each_view_is_the_panel_it_was_named_for(self, write_sheet: WriteSheet) -> None:
        package = write_sheet()
        (package.parent / SHEET_FILE).write_bytes(sheet_png(SHEET_SIZE, 2, 4))
        out, err = io.StringIO(), io.StringIO()
        command = CommandLine("dramakit", [faces_command(lambda: STUB, FFMPEG_TOOLS)])

        status = command.run(
            ["faces", "crop", *crop_arguments(package, views=ROW_OF_VIEWS)], out, err
        )

        assert (status, err.getvalue()) == (EXIT_OK, "")
        plates = package.parent / PLATES
        assert [centre_colour(plates / f"{SHEET_ID}-{name}.png") for name in (
            "front", "three_quarter_left", "three_quarter_right", "profile_left"
        )] == [panel_colour(panel) for panel in range(4)]  # fmt: skip
        assert f"({196}x{196})" in out.getvalue()
        assert GRID in crop_arguments(package)
