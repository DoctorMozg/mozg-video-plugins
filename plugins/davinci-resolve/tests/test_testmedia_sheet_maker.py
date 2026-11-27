"""Drawing a sheet with ffmpeg and ffprobe replaced by fakes: wiring, refusals and failures."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from dvrkit.cli_io import part_path
from dvrkit.testmedia_facts import PROBE_TIMEOUT_S
from dvrkit.testmedia_files import MIN_FREE_BYTES
from dvrkit.testmedia_kinds import ClipError
from dvrkit.testmedia_recipe import DEFAULT_FONTS, FontPaths, MissingFontError
from dvrkit.testmedia_sheet import (
    MAX_TILES,
    TIMEOUT_BASE_S,
    TIMEOUT_PER_TILE_S,
    Grid,
    MadeSheet,
    SheetMaker,
    sheet_command,
    tile_for,
)
from testmedia_docs import leftovers, values_after
from testmedia_fakes import facts_of, failed, plan_for, probe_document, with_video
from testmedia_sheet_docs import SheetPrograms, folder_of, png_header

LOGGER = "dvrkit.testmedia_sheet"
ROOMY = 2 * MIN_FREE_BYTES
NAMES = ["a.mp4", "b.mp4", "c.mp4"]
KINDS_OF = {"a.mp4": "plain-24n1", "b.mp4": "silent", "c.mp4": "damaged"}
DOCUMENTS = {name: probe_document(plan_for(kind)) for name, kind in KINDS_OF.items()}


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return folder_of(tmp_path, NAMES)


@pytest.fixture
def programs(tmp_path: Path, source: Path) -> SheetPrograms:
    fake = SheetPrograms(tmp_path, DOCUMENTS)
    fake.video_bytes = png_header(Grid(len(NAMES)).size)
    return fake


@pytest.fixture
def maker(programs: SheetPrograms) -> SheetMaker:
    return SheetMaker(run=programs, free_space=lambda folder: ROOMY)


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "sheet.png"


def expected_command(source: Path, target: Path, fonts: FontPaths = DEFAULT_FONTS) -> list[str]:
    tiles = [tile_for(source / name, facts_of(DOCUMENTS[name])) for name in NAMES]
    return sheet_command(tiles, part_path(target), fonts)


class TestDrawingASheet:
    def test_the_sheet_appears_at_the_target_and_nothing_else_is_left(
        self, maker: SheetMaker, source: Path, target: Path, tmp_path: Path
    ) -> None:
        maker.make(source, target)

        assert leftovers(tmp_path) == ["clips", "sheet.png"]

    def test_each_clip_is_read_once_in_the_order_of_its_name_and_then_ffmpeg_draws(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        maker.make(source, target)

        assert programs.programs() == ["ffprobe", "ffprobe", "ffprobe", "ffmpeg"]
        assert [Path(call[-1]).name for call in programs.calls[:3]] == NAMES

    def test_ffmpeg_gets_the_command_of_the_tiles_and_writes_a_staging_file(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        maker.make(source, target)

        assert list(programs.calls[-1]) == expected_command(source, target)
        assert programs.calls[-1][-1] == str(part_path(target))

    def test_the_labels_are_drawn_in_the_fonts_the_maker_was_given(
        self, programs: SheetPrograms, source: Path, target: Path, tmp_path: Path
    ) -> None:
        fonts = FontPaths(tmp_path / "bold.ttf", tmp_path / "regular.ttf")
        fonts.bold.write_bytes(b"")
        fonts.regular.write_bytes(b"")

        SheetMaker(fonts, programs, lambda folder: ROOMY).make(source, target)

        assert list(programs.calls[-1]) == expected_command(source, target, fonts)

    def test_the_result_describes_the_file_that_was_placed(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        made = maker.make(source, target)

        assert made == MadeSheet(
            path=target,
            tiles=tuple(NAMES),
            dimensions=(588, 392),
            sha256=hashlib.sha256(programs.video_bytes).hexdigest(),
            size=len(programs.video_bytes),
        )
        assert target.read_bytes() == programs.video_bytes

    def test_each_program_gets_its_own_time_limit(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        maker.make(source, target)

        assert [kwargs["timeout"] for kwargs in programs.kwargs] == [
            PROBE_TIMEOUT_S,
            PROBE_TIMEOUT_S,
            PROBE_TIMEOUT_S,
            TIMEOUT_BASE_S + TIMEOUT_PER_TILE_S * 3,
        ]

    def test_drawing_is_logged_with_the_count_and_the_folder(
        self,
        maker: SheetMaker,
        source: Path,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)

        maker.make(source, target)

        assert [record.getMessage() for record in caplog.records] == [
            f"drawing sheet.png from 3 clips of {source}"
        ]

    def test_the_sheet_may_lie_in_the_folder_of_the_clips_and_is_no_clip_there(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path
    ) -> None:
        maker.make(source, source / "first.png")
        again = maker.make(source, source / "second.png")

        assert again.tiles == tuple(NAMES)

    def test_more_clips_than_a_row_hold_go_into_the_next_row(
        self, tmp_path: Path, programs: SheetPrograms, target: Path
    ) -> None:
        names = [f"s{index}.mp4" for index in range(5)]
        folder = folder_of(tmp_path, names, "five")
        programs.documents = dict.fromkeys(names, DOCUMENTS["a.mp4"])
        programs.video_bytes = png_header(Grid(5).size)

        made = SheetMaker(run=programs, free_space=lambda path: ROOMY).make(folder, target)

        assert made.dimensions == (784, 784)
        assert "xstack=inputs=5:layout=0_0|196_0|392_0|588_0|0_392" in " ".join(programs.calls[-1])

    def test_a_relative_source_and_target_reach_the_programs_as_absolute_paths(
        self,
        maker: SheetMaker,
        programs: SheetPrograms,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)

        maker.make(Path("clips"), Path("sheet.png"))

        assert (tmp_path / "sheet.png").is_file()

    def test_a_folder_with_special_characters_in_its_name_is_one_word_for_ffmpeg(
        self, tmp_path: Path, programs: SheetPrograms, target: Path
    ) -> None:
        folder = folder_of(tmp_path, NAMES, "it's: a,b;[c] 100%")

        SheetMaker(run=programs, free_space=lambda path: ROOMY).make(folder, target)

        assert values_after(list(programs.calls[-1]), "-i") == [
            str(folder / name) for name in NAMES
        ]

    def test_two_sheets_of_one_folder_do_not_disturb_each_other(
        self, maker: SheetMaker, source: Path, tmp_path: Path
    ) -> None:
        maker.make(source, tmp_path / "one.png")
        maker.make(source, tmp_path / "two.png")

        assert leftovers(tmp_path) == ["clips", "one.png", "two.png"]

    @pytest.mark.parametrize("suffix", [".png", ".PNG", ".Png"])
    def test_the_suffix_of_the_target_may_be_in_capitals(
        self, maker: SheetMaker, source: Path, tmp_path: Path, suffix: str
    ) -> None:
        made = maker.make(source, tmp_path / f"sheet{suffix}")

        assert made.path.is_file()


class TestRefusingATarget:
    def test_an_existing_file_is_never_replaced(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        target.write_bytes(b"precious")

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {target}")):
            maker.make(source, target)

        assert target.read_bytes() == b"precious"
        assert programs.calls == []

    def test_an_existing_folder_is_refused(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        target.mkdir()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(source, target)

        assert programs.calls == []

    def test_a_link_to_a_file_is_refused_and_the_file_it_points_to_is_untouched(
        self, maker: SheetMaker, source: Path, target: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere.bin"
        elsewhere.write_bytes(b"keep")
        target.symlink_to(elsewhere)

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(source, target)

        assert elsewhere.read_bytes() == b"keep"

    def test_a_dangling_link_counts_as_taken(
        self, maker: SheetMaker, source: Path, target: Path, tmp_path: Path
    ) -> None:
        target.symlink_to(tmp_path / "nowhere")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(source, target)

        assert not (tmp_path / "nowhere").exists()

    def test_a_staging_file_left_by_someone_else_is_not_overwritten_either(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        staging = part_path(target)
        staging.write_bytes(b"theirs")

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {staging}")):
            maker.make(source, target)

        assert staging.read_bytes() == b"theirs"
        assert programs.calls == []

    def test_a_missing_folder_is_refused_with_its_name(
        self, maker: SheetMaker, source: Path, tmp_path: Path
    ) -> None:
        missing = tmp_path / "no" / "such"

        with pytest.raises(ClipError) as raised:
            maker.make(source, missing / "sheet.png")

        assert str(raised.value) == f"the folder of sheet.png does not exist: {missing}"

    @pytest.mark.parametrize(
        "name", ["sheet.jpg", "sheet", "sheet.png2", ".png", "sheet.", "a.mp4"]
    )
    def test_a_name_that_is_not_a_png_name_is_refused(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, tmp_path: Path, name: str
    ) -> None:
        with pytest.raises(ClipError) as raised:
            maker.make(source, tmp_path / name)

        assert str(raised.value) == (
            f"a sheet is a PNG picture, so its name must end in .png: {name}"
        )
        assert programs.calls == []

    def test_a_target_taken_during_the_run_is_not_replaced(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path, tmp_path: Path
    ) -> None:
        programs.on_ffmpeg = lambda staged: target.write_bytes(b"theirs")  # raced by another run

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {target}")):
            maker.make(source, target)

        assert leftovers(tmp_path) == ["clips", "sheet.png"]
        assert target.read_bytes() == b"theirs"


class TestRefusingASource:
    def test_a_folder_without_clips_has_nothing_to_show(
        self, maker: SheetMaker, programs: SheetPrograms, tmp_path: Path, target: Path
    ) -> None:
        empty = folder_of(tmp_path, ["notes.txt", "a.mov"], "empty")

        with pytest.raises(ClipError) as raised:
            maker.make(empty, target)

        assert str(raised.value) == f"there are no .mp4 clips in {empty} to show"
        assert programs.calls == []

    def test_a_missing_folder_is_refused(
        self, maker: SheetMaker, programs: SheetPrograms, tmp_path: Path, target: Path
    ) -> None:
        with pytest.raises(ClipError, match=re.escape(f"{tmp_path / 'gone'} is not a folder")):
            maker.make(tmp_path / "gone", target)

        assert programs.calls == []

    def test_a_clip_instead_of_a_folder_is_refused(
        self, maker: SheetMaker, source: Path, target: Path
    ) -> None:
        with pytest.raises(ClipError, match="is not a folder"):
            maker.make(source / "a.mp4", target)

    def test_forty_clips_are_the_most_a_sheet_shows(
        self, tmp_path: Path, programs: SheetPrograms, target: Path
    ) -> None:
        names = [f"s{index:02d}.mp4" for index in range(MAX_TILES)]
        folder = folder_of(tmp_path, names, "forty")
        programs.documents = dict.fromkeys(names, DOCUMENTS["a.mp4"])
        programs.video_bytes = png_header(Grid(MAX_TILES).size)

        made = SheetMaker(run=programs, free_space=lambda path: ROOMY).make(folder, target)

        assert len(made.tiles) == MAX_TILES

    def test_one_clip_more_than_that_is_refused_before_a_program_runs(
        self, tmp_path: Path, programs: SheetPrograms, target: Path
    ) -> None:
        folder = folder_of(
            tmp_path, [f"s{index:02d}.mp4" for index in range(MAX_TILES + 1)], "many"
        )

        with pytest.raises(ClipError) as raised:
            SheetMaker(run=programs, free_space=lambda path: ROOMY).make(folder, target)

        assert str(raised.value) == f"{folder} holds 41 clips; a sheet shows 40 at most"
        assert programs.calls == []

    def test_refusing_is_logged_as_a_warning(
        self,
        maker: SheetMaker,
        tmp_path: Path,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)
        empty = folder_of(tmp_path, [], "empty")

        with pytest.raises(ClipError):
            maker.make(empty, target)

        assert [record.getMessage() for record in caplog.records] == [f"no .mp4 clips in {empty}"]

    def test_too_many_clips_are_logged_as_a_warning(
        self,
        tmp_path: Path,
        programs: SheetPrograms,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)
        folder = folder_of(
            tmp_path, [f"s{index:02d}.mp4" for index in range(MAX_TILES + 1)], "many"
        )

        with pytest.raises(ClipError):
            SheetMaker(run=programs, free_space=lambda path: ROOMY).make(folder, target)

        assert [record.getMessage() for record in caplog.records] == [
            f"41 clips in {folder} are too many for one sheet"
        ]


class TestReadiness:
    def test_a_missing_font_stops_everything_before_a_program_runs(
        self, programs: SheetPrograms, source: Path, tmp_path: Path, target: Path
    ) -> None:
        fonts = FontPaths(tmp_path / "bold.ttf", DEFAULT_FONTS.regular)
        maker = SheetMaker(fonts, programs, lambda folder: ROOMY)

        with pytest.raises(MissingFontError, match=re.escape(str(tmp_path / "bold.ttf"))):
            maker.make(source, target)

        assert programs.calls == []
        assert leftovers(tmp_path) == ["clips"]

    def test_the_regular_font_counts_too(self, programs: SheetPrograms, tmp_path: Path) -> None:
        maker = SheetMaker(FontPaths(DEFAULT_FONTS.bold, tmp_path / "reg.ttf"), programs)

        with pytest.raises(MissingFontError, match=re.escape("reg.ttf")):
            maker.check_ready(tmp_path)

    def test_free_space_is_asked_for_the_folder_of_the_target(
        self, programs: SheetPrograms, source: Path, target: Path, tmp_path: Path
    ) -> None:
        asked: list[Path] = []

        def free(folder: Path) -> int:
            asked.append(folder)
            return ROOMY

        SheetMaker(run=programs, free_space=free).make(source, target)

        assert asked == [tmp_path]

    def test_exactly_one_gibibyte_free_is_enough(
        self, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        SheetMaker(run=programs, free_space=lambda folder: MIN_FREE_BYTES).make(source, target)

        assert target.is_file()

    def test_less_than_one_gibibyte_free_is_refused_before_a_program_runs(
        self, programs: SheetPrograms, source: Path, target: Path, tmp_path: Path
    ) -> None:
        maker = SheetMaker(run=programs, free_space=lambda folder: MIN_FREE_BYTES - 1)

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert (
            str(raised.value) == f"only 1.00 GiB are free in {tmp_path}; at least 1 GiB is needed"
        )
        assert programs.calls == []

    def test_a_folder_that_is_not_a_path_is_a_caller_error(self, maker: SheetMaker) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            maker.check_ready("/tmp")  # type: ignore[arg-type]


class TestFailures:
    @pytest.fixture(autouse=True)
    def _nothing_may_stay_behind(self, tmp_path: Path) -> Iterator[None]:
        yield
        assert leftovers(tmp_path) == ["clips"]

    def test_a_clip_ffprobe_cannot_read_is_named_and_nothing_is_drawn(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.ffprobe_error = failed(["ffprobe"], "Invalid data found when processing input")

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == (
            "ffprobe could not read a.mp4: "
            "ffprobe failed (Invalid data found when processing input)"
        )
        assert "ffmpeg" not in programs.programs()

    def test_a_clip_without_a_picture_that_decodes_is_named_and_nothing_is_drawn(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.documents["b.mp4"] = with_video(DOCUMENTS["b.mp4"], nb_read_frames="0")

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == "no picture of 'b.mp4' decodes, so it cannot be shown"
        assert "ffmpeg" not in programs.programs()

    def test_ffmpeg_failing_says_what_it_wrote_last(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.ffmpeg_error = failed(["ffmpeg"], "Error initializing filters\nInvalid argument")

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == (
            "ffmpeg could not draw sheet.png: "
            "ffmpeg failed (Error initializing filters | Invalid argument)"
        )

    def test_ffmpeg_failing_is_logged_as_a_warning_with_the_file(
        self,
        maker: SheetMaker,
        programs: SheetPrograms,
        source: Path,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.testmedia_tools")
        programs.ffmpeg_error = failed(["ffmpeg"], "disk full")

        with pytest.raises(ClipError):
            maker.make(source, target)

        assert [record.getMessage() for record in caplog.records] == [
            "ffmpeg could not draw sheet.png: ffmpeg failed (disk full)"
        ]

    def test_half_written_staging_bytes_are_removed_when_ffmpeg_fails(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.on_ffmpeg = lambda staged: staged.write_bytes(b"half")
        programs.ffmpeg_error = failed(["ffmpeg"], "disk full")

        with pytest.raises(ClipError, match="disk full"):
            maker.make(source, target)

    def test_ffmpeg_taking_too_long_says_how_long_it_had(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 1)

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == "ffmpeg took longer than 39 s to draw sheet.png"

    @pytest.mark.parametrize("writes_file", [False, True], ids=["no file", "empty file"])
    def test_ffmpeg_finishing_without_a_usable_file_is_a_failure(
        self,
        maker: SheetMaker,
        programs: SheetPrograms,
        source: Path,
        target: Path,
        writes_file: bool,
    ) -> None:
        programs.writes_file = writes_file
        programs.video_bytes = b""

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == "ffmpeg finished but wrote no file for sheet.png"

    def test_a_result_that_is_no_png_is_refused(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.video_bytes = b"not a picture at all, but long enough to be read as a header"

        with pytest.raises(ClipError, match=re.escape("sheet.png.part is not a PNG picture")):
            maker.make(source, target)

    def test_a_png_of_the_wrong_size_is_refused_with_both_sizes(
        self, maker: SheetMaker, programs: SheetPrograms, source: Path, target: Path
    ) -> None:
        programs.video_bytes = png_header((196, 392))

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == "sheet.png came out 196x392, expected 588x392"

    def test_a_filesystem_without_hard_links_is_a_clip_error(
        self, maker: SheetMaker, source: Path, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_links(origin: object, destination: object) -> None:
            raise PermissionError(1, "Operation not permitted")

        monkeypatch.setattr(os, "link", no_links)

        with pytest.raises(ClipError) as raised:
            maker.make(source, target)

        assert str(raised.value) == (
            f"cannot place the file at {target}: [Errno 1] Operation not permitted"
        )


class TestCallerErrors:
    @pytest.mark.parametrize("path", [None, "clips", b"clips", 5])
    def test_a_source_that_is_no_path_is_refused(
        self, maker: SheetMaker, target: Path, path: object
    ) -> None:
        with pytest.raises(ValueError, match="source must be a Path"):
            maker.make(path, target)  # type: ignore[arg-type]

    @pytest.mark.parametrize("path", [None, "sheet.png", b"sheet.png", 5])
    def test_a_target_that_is_no_path_is_refused(
        self, maker: SheetMaker, source: Path, path: object
    ) -> None:
        with pytest.raises(ValueError, match="target must be a Path"):
            maker.make(source, path)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fonts", [None, "DejaVu", (Path("a"), Path("b"))])
    def test_fonts_that_are_no_font_paths_are_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            SheetMaker(fonts)  # type: ignore[arg-type]
