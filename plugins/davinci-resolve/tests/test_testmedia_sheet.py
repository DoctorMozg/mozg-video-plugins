"""The contact sheet parts that need no video: layout, labels, the command, the PNG header."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from dvrkit.testmedia_facts import ClipFacts
from dvrkit.testmedia_kinds import ClipError
from dvrkit.testmedia_recipe import (
    CAPTION_COLOUR,
    DEFAULT_FONTS,
    TITLE_COLOUR,
    FontPaths,
    escape_option,
)
from dvrkit.testmedia_sheet import (
    BACKGROUND,
    DETAIL_CHARS,
    MARGIN,
    MAX_TILES,
    NAME_CHARS,
    PICTURE_H,
    TILE_H,
    WARNING_COLOUR,
    Grid,
    Tile,
    label_lines,
    list_clips,
    png_size,
    sample_time,
    sheet_command,
    sheet_graph,
    tile_for,
)
from testmedia_docs import sealed_folder, values_after
from testmedia_fakes import facts_of, plan_for, probe_document, with_video
from testmedia_sheet_docs import PNG_SIGNATURE, folder_of, png_header

DOC = probe_document(plan_for("plain-24n1"))
PLAIN = facts_of(DOC)


def facts_for(kind: str) -> ClipFacts:
    return facts_of(probe_document(plan_for(kind)))


def tiles_for(count: int, name: str = "t{}.mp4") -> list[Tile]:
    return [tile_for(Path("/clips") / name.format(index), PLAIN) for index in range(count)]


class TestGrid:
    @pytest.mark.parametrize(
        ("count", "columns", "rows"),
        [
            (1, 1, 1),
            (2, 2, 1),
            (3, 3, 1),
            (4, 4, 1),
            (5, 4, 2),
            (7, 4, 2),
            (8, 4, 2),
            (9, 4, 3),
            (40, 4, 10),
        ],
    )
    def test_tiles_fill_rows_of_at_most_four(self, count: int, columns: int, rows: int) -> None:
        grid = Grid(count)

        assert (grid.columns, grid.rows) == (columns, rows)

    @pytest.mark.parametrize(
        ("count", "size"), [(1, (196, 392)), (4, (784, 392)), (7, (784, 784)), (40, (784, 3920))]
    )
    def test_the_canvas_is_whole_tiles_of_196_by_392(
        self, count: int, size: tuple[int, int]
    ) -> None:
        assert Grid(count).size == size

    @pytest.mark.parametrize(
        ("index", "position"),
        [(0, (0, 0)), (1, (196, 0)), (3, (588, 0)), (4, (0, 392)), (6, (392, 392))],
    )
    def test_tiles_are_laid_left_to_right_and_then_top_to_bottom(
        self, index: int, position: tuple[int, int]
    ) -> None:
        assert Grid(7).position(index) == position

    @pytest.mark.parametrize("count", [0, -1])
    def test_a_count_below_one_is_refused(self, count: int) -> None:
        with pytest.raises(
            ValueError, match=rf"tile count must be a whole number, 1 or more, got {count}"
        ):
            Grid(count)

    @pytest.mark.parametrize("count", [MAX_TILES + 1, 1000])
    def test_a_count_over_the_limit_is_refused(self, count: int) -> None:
        with pytest.raises(ValueError, match=rf"a sheet holds at most 40 tiles, got {count}"):
            Grid(count)

    @pytest.mark.parametrize("count", [True, 2.5, "3", None, float("nan")])
    def test_a_count_that_is_no_whole_number_is_refused(self, count: object) -> None:
        with pytest.raises(ValueError, match="tile count must be a whole number"):
            Grid(count)  # type: ignore[arg-type]

    @pytest.mark.parametrize("index", [3, 4, 100])
    def test_an_index_outside_the_grid_is_refused(self, index: int) -> None:
        with pytest.raises(ValueError, match=rf"tile index must be below 3, got {index}"):
            Grid(3).position(index)

    @pytest.mark.parametrize("index", [-1, True, 1.5, "1", None])
    def test_an_index_that_is_no_count_is_refused(self, index: object) -> None:
        with pytest.raises(ValueError, match="tile index must be a whole number"):
            Grid(3).position(index)  # type: ignore[arg-type]


class TestLabelLines:
    def test_a_plain_clip_shows_its_name_its_picture_and_its_sound(self) -> None:
        lines = label_lines("s01.mp4", PLAIN)

        assert [line.text for line in lines] == [
            "s01.mp4",
            "144x256 · 24 fps · 1.0 s",
            "aac 48 kHz 2 ch",
        ]

    @pytest.mark.parametrize(
        ("kind", "last"),
        [
            ("aac-32k-mono", "aac 32 kHz 1 ch"),
            ("aac-44k-stereo", "aac 44.1 kHz 2 ch"),
            ("silent", "no sound"),
            ("damaged", "cut off: 12 of 25 frames"),
        ],
    )
    def test_the_last_line_tells_the_sound_or_that_the_file_is_cut_off(
        self, kind: str, last: str
    ) -> None:
        assert label_lines("a.mp4", facts_for(kind))[2].text == last

    def test_only_a_cut_off_clip_is_flagged_in_the_warning_colour(self) -> None:
        flagged = label_lines("a.mp4", facts_for("damaged"))
        calm = label_lines("a.mp4", facts_for("silent"))

        assert [line.colour for line in flagged] == [TITLE_COLOUR, CAPTION_COLOUR, WARNING_COLOUR]
        assert [line.colour for line in calm] == [TITLE_COLOUR, CAPTION_COLOUR, CAPTION_COLOUR]

    def test_the_name_is_bold_and_the_two_lines_of_facts_are_smaller_and_plain(self) -> None:
        lines = label_lines("a.mp4", PLAIN)

        assert [(line.bold, line.size, line.alpha) for line in lines] == [
            (True, 14, 1.0),
            (False, 11, 0.85),
            (False, 11, 1.0),
        ]

    def test_the_lines_stand_one_under_the_other_inside_the_label_of_the_tile(self) -> None:
        lines = label_lines("a.mp4", PLAIN)
        tops = [line.y for line in lines]

        assert tops == sorted(set(tops))
        assert tops[0] >= MARGIN + PICTURE_H
        assert tops[-1] + lines[-1].size <= TILE_H - MARGIN

    @pytest.mark.parametrize(
        ("rate", "shown"), [("24/1", "24 fps"), ("30000/1001", "29.97 fps"), ("0/0", "0 fps")]
    )
    def test_the_rate_is_shown_without_trailing_zeros(self, rate: str, shown: str) -> None:
        facts = facts_of(with_video(DOC, r_frame_rate=rate, avg_frame_rate=rate))

        assert shown in label_lines("a.mp4", facts)[1].text

    def test_a_name_at_the_limit_is_kept(self) -> None:
        name = "a" * (NAME_CHARS - 4) + ".mp4"

        assert label_lines(name, PLAIN)[0].text == name

    def test_a_name_one_over_the_limit_is_cut_with_an_ellipsis(self) -> None:
        name = "a" * (NAME_CHARS - 3) + ".mp4"

        assert label_lines(name, PLAIN)[0].text == name[: NAME_CHARS - 1] + "…"

    def test_whitespace_in_a_name_is_folded_and_a_control_character_shows_as_a_question_mark(
        self,
    ) -> None:
        assert label_lines("a\nb\tc\x00.mp4", PLAIN)[0].text == "a b c?.mp4"

    def test_the_facts_line_is_cut_when_the_numbers_are_huge(self) -> None:
        facts = facts_of(with_video(DOC, width=10**9))

        shown = label_lines("a.mp4", facts)[1].text

        assert len(shown) == DETAIL_CHARS
        assert shown.endswith("…")

    @pytest.mark.parametrize("name", [None, 5, b"a.mp4", Path("a.mp4")])
    def test_a_name_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="name must be a str"):
            label_lines(name, PLAIN)  # type: ignore[arg-type]

    @pytest.mark.parametrize("facts", [None, "x", {}, DOC])
    def test_facts_that_are_no_facts_are_refused(self, facts: object) -> None:
        with pytest.raises(ValueError, match="facts must be a ClipFacts"):
            label_lines("a.mp4", facts)  # type: ignore[arg-type]


class TestSampleTime:
    @pytest.mark.parametrize(
        ("kind", "moment"), [("plain-24n1", 0.26), ("damaged", 0.125), ("footage-like", 0.25)]
    )
    def test_the_picture_is_taken_a_quarter_of_the_way_into_what_decodes(
        self, kind: str, moment: float
    ) -> None:
        assert sample_time(facts_for(kind)) == moment

    def test_the_moment_follows_the_decoded_frames_and_not_the_stated_length(self) -> None:
        assert sample_time(facts_of(with_video(DOC, duration="8.000000"))) == 0.26

    def test_without_a_readable_rate_the_stated_length_is_used(self) -> None:
        facts = facts_of(with_video(DOC, r_frame_rate="0/0", duration="8.000000"))

        assert sample_time(facts) == 2.0

    def test_the_moment_is_rounded_to_a_millisecond(self) -> None:
        assert sample_time(facts_of(with_video(DOC, nb_read_frames="7"))) == 0.073

    @pytest.mark.parametrize("facts", [None, "x", DOC])
    def test_facts_that_are_no_facts_are_refused(self, facts: object) -> None:
        with pytest.raises(ValueError, match="facts must be a ClipFacts"):
            sample_time(facts)  # type: ignore[arg-type]


class TestTileFor:
    def test_a_tile_carries_the_path_the_moment_and_the_label(self) -> None:
        tile = tile_for(Path("/clips/s01.mp4"), PLAIN)

        assert tile == Tile(
            Path("/clips/s01.mp4"), sample_time(PLAIN), label_lines("s01.mp4", PLAIN)
        )

    def test_one_decoded_picture_is_enough(self) -> None:
        tile = tile_for(Path("/clips/a.mp4"), facts_of(with_video(DOC, nb_read_frames="1")))

        assert tile.sample_s == 0.01

    def test_a_clip_without_a_picture_that_decodes_cannot_be_shown(self) -> None:
        facts = facts_of(with_video(DOC, nb_read_frames="0"))

        with pytest.raises(ClipError) as raised:
            tile_for(Path("/clips/s06.mp4"), facts)

        assert str(raised.value) == "no picture of 's06.mp4' decodes, so it cannot be shown"

    def test_the_name_in_that_message_is_quoted_and_cut(self) -> None:
        facts = facts_of(with_video(DOC, nb_read_frames="0"))

        with pytest.raises(ClipError) as raised:
            tile_for(Path("/clips/x\ny" + "z" * 5000 + ".mp4"), facts)

        assert "x\\ny" in str(raised.value)
        assert len(str(raised.value)) < 400

    @pytest.mark.parametrize("path", ["a.mp4", None, b"a.mp4"])
    def test_a_path_that_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            tile_for(path, PLAIN)  # type: ignore[arg-type]

    @pytest.mark.parametrize("facts", [None, "x", DOC])
    def test_facts_that_are_no_facts_are_refused(self, facts: object) -> None:
        with pytest.raises(ValueError, match="facts must be a ClipFacts"):
            tile_for(Path("a.mp4"), facts)  # type: ignore[arg-type]


class TestSheetGraph:
    def test_every_clip_has_a_chain_from_its_input_to_its_tile(self) -> None:
        chains = sheet_graph(tiles_for(3)).split(";")[:3]

        assert [(chain.split(",")[0], chain[-4:]) for chain in chains] == [
            ("[0:v]trim=end_frame=1", "[t0]"),
            ("[1:v]trim=end_frame=1", "[t1]"),
            ("[2:v]trim=end_frame=1", "[t2]"),
        ]

    def test_a_picture_is_fitted_in_its_box_and_set_in_the_middle_of_its_tile(self) -> None:
        chain = sheet_graph(tiles_for(2)).split(";")[0]

        assert "setpts=PTS-STARTPTS,scale=180:320:force_original_aspect_ratio=decrease," in chain
        assert f"pad=196:392:8+(180-iw)/2:8+(320-ih)/2:color={BACKGROUND},setsar=1," in chain

    def test_the_picture_turns_to_rgb_before_the_padding_so_the_background_is_exact(self) -> None:
        chain = sheet_graph(tiles_for(2)).split(";")[0]

        assert chain.index("format=rgb24") < chain.index("pad=")

    def test_each_chain_draws_the_three_lines_of_its_label(self) -> None:
        chains = sheet_graph(tiles_for(3)).split(";")[:3]

        assert [chain.count("drawtext=") for chain in chains] == [3, 3, 3]

    def test_the_tiles_are_stacked_in_the_layout_of_the_grid(self) -> None:
        stack = sheet_graph(tiles_for(5)).split(";")[-1]

        assert stack == (
            "[t0][t1][t2][t3][t4]xstack=inputs=5:layout=0_0|196_0|392_0|588_0|0_392"
            f":fill={BACKGROUND}[sheet]"
        )

    def test_one_tile_needs_no_stacking(self) -> None:
        graph = sheet_graph(tiles_for(1))

        assert graph.endswith(";[t0]null[sheet]")
        assert "xstack" not in graph

    def test_the_text_of_a_label_reaches_the_graph_escaped(self) -> None:
        tile = tile_for(Path("/clips/it's: a.mp4"), PLAIN)

        graph = sheet_graph([tile])

        assert ":text=it\\\\\\'s\\\\: a.mp4:" in graph
        assert all(f":text={escape_option(line.text)}:" in graph for line in tile.lines)

    def test_the_fonts_may_be_other_ones(self) -> None:
        odd = FontPaths(Path("/tmp/b.ttf"), Path("/tmp/r.ttf"))

        graph = sheet_graph(tiles_for(2), odd)

        assert "fontfile=/tmp/b.ttf:" in graph
        assert "fontfile=/tmp/r.ttf:" in graph
        assert str(DEFAULT_FONTS.bold) not in graph

    def test_the_limit_of_tiles_is_forty(self) -> None:
        assert sheet_graph(tiles_for(MAX_TILES)).count("drawtext=") == 3 * MAX_TILES

    def test_no_tiles_or_too_many_are_refused(self) -> None:
        with pytest.raises(ValueError, match="tile count must be a whole number, 1 or more, got 0"):
            sheet_graph([])
        with pytest.raises(ValueError, match="a sheet holds at most 40 tiles, got 41"):
            sheet_graph(tiles_for(MAX_TILES + 1))

    @pytest.mark.parametrize("fonts", [None, "DejaVuSans.ttf", (DEFAULT_FONTS.bold,)])
    def test_something_that_is_no_font_pair_is_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            sheet_graph(tiles_for(2), fonts)  # type: ignore[arg-type]


class TestSheetCommand:
    OUT = Path("/work/sheet.png.part")

    def test_it_runs_quietly_without_input_and_never_overwrites(self) -> None:
        command = sheet_command(tiles_for(2), self.OUT)

        assert command[:6] == ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n"]

    def test_every_clip_is_opened_at_its_moment_by_its_absolute_path_in_order(self) -> None:
        tiles = [
            tile_for(Path(f"/clips/{name}.mp4"), facts_for(name))
            for name in ("plain-24n1", "damaged")
        ]

        command = sheet_command(tiles, self.OUT)

        assert values_after(command, "-ss") == ["0.260", "0.125"]
        assert values_after(command, "-i") == ["/clips/plain-24n1.mp4", "/clips/damaged.mp4"]

    def test_a_relative_clip_that_looks_like_an_option_is_made_absolute(self) -> None:
        tile = tile_for(Path("-odd.mp4"), PLAIN)

        opened = values_after(sheet_command([tile, tile], self.OUT), "-i")

        assert opened == [str(Path("-odd.mp4").absolute())] * 2
        assert Path(opened[0]).is_absolute()

    def test_the_graph_is_the_one_of_the_tiles(self) -> None:
        tiles = tiles_for(3)

        assert values_after(sheet_command(tiles, self.OUT), "-filter_complex") == [
            sheet_graph(tiles)
        ]

    def test_the_result_is_one_png_picture_written_to_the_output(self) -> None:
        command = sheet_command(tiles_for(2), self.OUT)

        assert command[-11:] == [
            "-map",
            "[sheet]",
            "-frames:v",
            "1",
            "-c:v",
            "png",
            "-f",
            "image2",
            "-update",
            "1",
            str(self.OUT),
        ]

    def test_a_relative_output_that_looks_like_an_option_is_made_absolute(self) -> None:
        command = sheet_command(tiles_for(2), Path("-sheet.png.part"))

        assert command[-1] == str(Path("-sheet.png.part").absolute())
        assert Path(command[-1]).is_absolute()

    @pytest.mark.parametrize("output", ["sheet.png", None, b"x"])
    def test_an_output_that_is_no_path_is_refused(self, output: object) -> None:
        with pytest.raises(ValueError, match="output must be a Path"):
            sheet_command(tiles_for(2), output)  # type: ignore[arg-type]

    def test_no_tiles_are_refused(self) -> None:
        with pytest.raises(ValueError, match="tile count"):
            sheet_command([], self.OUT)


class TestPngSize:
    def test_the_size_comes_from_the_header(self, tmp_path: Path) -> None:
        picture = tmp_path / "a.png"
        picture.write_bytes(png_header((784, 392)))

        assert png_size(picture) == (784, 392)

    def test_only_the_header_decides_the_size(self, tmp_path: Path) -> None:
        picture = tmp_path / "a.png"
        picture.write_bytes(png_header((65536, 1)) + b"\x00" * 1000)

        assert png_size(picture) == (65536, 1)

    @pytest.mark.parametrize(
        "data",
        [
            b"",
            PNG_SIGNATURE,
            png_header((1, 1))[:23],
            b"\xff\xd8\xff\xe0" + b"\x00" * 40,
            b"x" * 100,
            PNG_SIGNATURE + b"\x00\x00\x00\x0dIDHR" + b"\x00" * 20,
        ],
    )
    def test_a_file_that_is_no_png_is_refused(self, tmp_path: Path, data: bytes) -> None:
        picture = tmp_path / "a.png"
        picture.write_bytes(data)

        with pytest.raises(ClipError, match=re.escape("a.png is not a PNG picture")):
            png_size(picture)

    def test_the_signature_counts_even_when_the_rest_of_the_header_is_right(
        self, tmp_path: Path
    ) -> None:
        picture = tmp_path / "a.png"
        picture.write_bytes(b"\x89PNX\r\n\x1a\n" + png_header((3, 4))[len(PNG_SIGNATURE) :])

        with pytest.raises(ClipError, match=re.escape("a.png is not a PNG picture")):
            png_size(picture)

    def test_a_file_that_is_missing_cannot_be_read(self, tmp_path: Path) -> None:
        with pytest.raises(ClipError, match=re.escape("cannot read missing.png: [Errno 2]")):
            png_size(tmp_path / "missing.png")

    def test_a_folder_cannot_be_read(self, tmp_path: Path) -> None:
        (tmp_path / "here.png").mkdir()

        with pytest.raises(ClipError, match=re.escape("cannot read here.png: [Errno 21]")):
            png_size(tmp_path / "here.png")

    @pytest.mark.parametrize("path", ["a.png", None, b"a.png"])
    def test_a_path_that_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            png_size(path)  # type: ignore[arg-type]


class TestListClips:
    def test_the_mp4_files_come_by_name(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["b.mp4", "a.mp4", "c.mp4"])

        assert [clip.name for clip in list_clips(folder)] == ["a.mp4", "b.mp4", "c.mp4"]

    def test_names_are_ordered_by_code_point_and_not_by_locale(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.mp4", "B.mp4", "_.mp4", "10.mp4", "9.mp4"])

        assert [clip.name for clip in list_clips(folder)] == [
            "10.mp4",
            "9.mp4",
            "B.mp4",
            "_.mp4",
            "a.mp4",
        ]

    def test_only_mp4_files_are_clips(self, tmp_path: Path) -> None:
        names = ["a.mp4", "b.mov", "c.json", "d.mp4.part", "e.mp4.bak", "mp4", ".mp4", "f.png"]
        folder = folder_of(tmp_path, names)

        assert [clip.name for clip in list_clips(folder)] == ["a.mp4"]

    def test_the_suffix_may_be_in_capitals(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.MP4", "b.Mp4"])

        assert [clip.name for clip in list_clips(folder)] == ["a.MP4", "b.Mp4"]

    def test_a_folder_named_like_a_clip_is_no_clip(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.mp4"])
        (folder / "dir.mp4").mkdir()

        assert [clip.name for clip in list_clips(folder)] == ["a.mp4"]

    def test_a_link_to_a_clip_is_a_clip_and_a_dangling_one_is_not(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.mp4"])
        (folder / "linked.mp4").symlink_to(folder / "a.mp4")
        (folder / "dangling.mp4").symlink_to(folder / "gone.mp4")

        assert [clip.name for clip in list_clips(folder)] == ["a.mp4", "linked.mp4"]

    def test_clips_in_folders_below_are_not_listed(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.mp4"])
        (folder / "below").mkdir()
        (folder / "below" / "b.mp4").write_bytes(b"")

        assert [clip.name for clip in list_clips(folder)] == ["a.mp4"]

    def test_names_with_spaces_and_unicode_are_kept(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["ein Clip.mp4", "клип.mp4"])

        assert {clip.name for clip in list_clips(folder)} == {"ein Clip.mp4", "клип.mp4"}

    def test_an_empty_folder_has_no_clips(self, tmp_path: Path) -> None:
        assert list_clips(folder_of(tmp_path, [])) == []

    def test_each_clip_is_given_with_its_folder(self, tmp_path: Path) -> None:
        folder = folder_of(tmp_path, ["a.mp4"])

        assert list_clips(folder) == [folder / "a.mp4"]

    def test_something_that_is_no_folder_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "file.mp4").write_bytes(b"")

        with pytest.raises(ClipError, match=re.escape(f"{tmp_path / 'file.mp4'} is not a folder")):
            list_clips(tmp_path / "file.mp4")
        with pytest.raises(ClipError, match="is not a folder"):
            list_clips(tmp_path / "missing")

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
    def test_a_folder_that_cannot_be_listed_is_refused_with_the_reason(
        self, tmp_path: Path
    ) -> None:
        with sealed_folder(tmp_path / "sealed") as folder:
            folder.chmod(0o000)

            with pytest.raises(ClipError) as caught:
                list_clips(folder)

        assert str(caught.value).startswith(f"cannot read the folder {folder}: ")
        assert "Permission denied" in str(caught.value)

    @pytest.mark.parametrize("folder", ["clips", None, b"clips"])
    def test_a_folder_that_is_no_path_is_refused(self, folder: object) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            list_clips(folder)  # type: ignore[arg-type]
