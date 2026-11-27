"""Contact sheets of a bound cut: where the frames are taken, how they fill the sheets, the cell
map, and the ffmpeg calls on a clip made in the test."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from cut_docs import cut, lavfi_clip, shot
from dramakit.cut_frames import (
    MAP_FILE,
    CutFramesError,
    FrameTools,
    cell_size,
    cells_of,
    ffmpeg_grab,
    write_sheets,
)
from dramakit.cut_manifest import BoundShot, Window
from dramakit.image_crop import ffprobe_size
from dramakit.panel_grid import PixelSize

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are not installed",
)


class FakeTools:
    """Writes a placeholder file for each frame and sheet, and keeps what it was asked for."""

    def __init__(self) -> None:
        self.grabs: list[tuple[str, float]] = []
        self.sheets: list[int] = []

    def grab(self, source: Path, at_s: float, cell: PixelSize, target: Path) -> None:
        self.grabs.append((source.name, round(at_s, 3)))
        target.write_bytes(b"frame")

    def tile(self, cells: Sequence[Path], columns: int, target: Path) -> None:
        assert all(each.is_file() for each in cells)
        self.sheets.append(len(cells))
        target.write_bytes(b"sheet")

    @property
    def tools(self) -> FrameTools:
        return FrameTools(grab=self.grab, tile=self.tile)


def placed(tmp_path: Path, *shots: BoundShot) -> list[BoundShot]:
    """The shots with their files made in `tmp_path`, so the takes are found."""
    for each in shots:
        (tmp_path / f"{each.shot_id}.mp4").write_bytes(b"take")
    return [replace(each, file=tmp_path / f"{each.shot_id}.mp4") for each in shots]


class TestWhereTheFramesAre:
    def test_three_frames_at_a_sixth_a_half_and_five_sixths_of_the_window(self) -> None:
        framed = cells_of(cut(shot("s01", 1, window=Window(1.0, 4.0), planned_s=3.0)))
        assert [(each.part, each.take_s) for each in framed[0].cells] == [
            ("1/6", 1.5),
            ("1/2", 2.5),
            ("5/6", 3.5),
        ]

    def test_cut_seconds_follow_the_bound_lengths_and_an_insert_its_anchor(self) -> None:
        bound = cut(
            shot("s01", 1),
            shot("s02", 2, window=Window(0.0, 1.2)),
            shot("s03", 3, insert_over="s02", at_s=0.6, window=Window(0.0, 0.6)),
            shot("s04", 4),
        )
        starts = {each.shot_id: each.cells[0].cut_s for each in cells_of(bound)}
        assert starts == pytest.approx({"s01": 2 / 6, "s02": 2.2, "s03": 2.7, "s04": 3.2 + 2 / 6})

    def test_a_gap_gives_no_frame(self) -> None:
        bound = cut(shot("s01", 1), shot("s02", 2, status="missing", file=None), shot("s03", 3))
        assert [each.shot_id for each in cells_of(bound)] == ["s01", "s03"]
        assert cells_of(bound)[1].cells[0].cut_s == pytest.approx(4 + 2 / 6)

    @pytest.mark.parametrize(
        ("width", "height", "cell"),
        [
            (1080, 1920, PixelSize(216, 384)),
            (1920, 1080, PixelSize(384, 216)),
            (720, 720, PixelSize(384, 384)),
        ],
    )
    def test_a_cell_is_384_px_on_the_long_side(
        self, width: int, height: int, cell: PixelSize
    ) -> None:
        assert cell_size(width, height) == cell


class TestTheSheets:
    def test_five_shots_to_a_sheet_and_a_map_of_every_cell(self, tmp_path: Path) -> None:
        shots = placed(tmp_path, *(shot(f"s{number:02d}", number) for number in range(1, 7)))
        fake = FakeTools()
        sheets = write_sheets(cut(*shots), tmp_path / "round", fake.tools)
        assert fake.sheets == [15, 3]
        assert [each.path.name for each in sheets.sheets] == ["sheet-01.png", "sheet-02.png"]
        assert sheets.cells == 18
        text = (tmp_path / "round" / MAP_FILE).read_text(encoding="utf-8")
        assert "  row 2 cell 2  s02  5/6  take 1.67 s  cut 3.67 s" in text
        assert "sheet-02.png\n  row 1 cell 1  s06  1/6" in text
        assert not [each for each in (tmp_path / "round").iterdir() if each.name.startswith(".")]

    def test_a_shorter_run_removes_the_sheets_it_no_longer_makes(self, tmp_path: Path) -> None:
        folder = tmp_path / "round"
        folder.mkdir()
        (folder / "sheet-03.png").write_bytes(b"old")
        shots = placed(tmp_path, shot("s01", 1))
        write_sheets(cut(*shots), folder, FakeTools().tools)
        assert sorted(each.name for each in folder.glob("sheet-*.png")) == ["sheet-01.png"]

    def test_a_missing_take_is_named_before_any_frame_is_taken(self, tmp_path: Path) -> None:
        shots = placed(tmp_path, shot("s01", 1))
        fake = FakeTools()
        gone = shot("s02", 2, file=tmp_path / "gone.mp4")
        with pytest.raises(CutFramesError) as caught:
            write_sheets(cut(*shots, gone), tmp_path, fake.tools)
        assert "1 take of the bound cut cannot be found (s02: " in str(caught.value)
        assert str(tmp_path / "gone.mp4") in str(caught.value)
        assert fake.grabs == []


@needs_ffmpeg
class TestOnAClip:
    def test_a_one_second_clip_gives_three_frames_and_one_sheet(self, tmp_path: Path) -> None:
        clip = lavfi_clip(tmp_path / "s01.mp4")
        bound = cut(shot("s01", 1, file=clip, window=Window(0.0, 1.0), planned_s=1.0))
        sheets = write_sheets(bound, tmp_path / "round")
        (sheet,) = sheets.sheets
        assert [each.part for each in sheet.cells] == ["1/6", "1/2", "5/6"]
        first = sheet.cells[0]
        assert (first.take_s, first.cut_s) == pytest.approx((1 / 6, 1 / 6))
        # One row of four 384 x 216 cells, 4 px between and around them.
        assert ffprobe_size(sheet.path) == PixelSize(4 * 384 + 5 * 4, 216 + 2 * 4)

    def test_a_window_past_the_end_of_the_take_is_named(self, tmp_path: Path) -> None:
        clip = lavfi_clip(tmp_path / "s01.mp4")
        with pytest.raises(CutFramesError, match="ends before its bound window"):
            ffmpeg_grab(clip, 3.0, PixelSize(384, 216), tmp_path / "late.png")
