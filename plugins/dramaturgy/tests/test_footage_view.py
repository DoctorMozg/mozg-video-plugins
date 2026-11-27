"""The clip inventory and the transcript as text."""

from __future__ import annotations

import json

import pytest
from dramakit.footage_inventory import Inventory, LeftOut, read_inventory
from dramakit.footage_transcript import read_transcript
from dramakit.footage_view import inventory_text, transcript_text
from dramakit.package import Clip
from footage_docs import Json, Media, probe_text, segment_json, unprobed, word_json

CLIP = Media("/shoot/A001_C003.mov", duration_s=41.2)
SILENT = Media("/shoot/B2.mov", duration_s=12.0, fps=25.0, avg_fps=25.0, audio=False)
STILL = Media("/shoot/title.png", kind="image", duration_s=None, audio=False)


def inventory_view(*entries: Json) -> list[str]:
    return inventory_text(read_inventory(probe_text(*entries)), "shoot.json").split("\n")


def transcript_view(*segments: Json) -> list[str]:
    return transcript_text(read_transcript(json.dumps(list(segments))), "talk.json").split("\n")


def bare(clip: Clip) -> list[str]:
    return inventory_text(Inventory("dvr-probe", (clip,), (), ()), "x.json").split("\n")


class TestInventory:
    def test_the_headline_names_the_source_the_kind_and_the_counts(self) -> None:
        lines = inventory_view(
            CLIP.entry(), STILL.entry(), unprobed("/shoot/gone.mov", "gone"), SILENT.entry()
        )

        assert lines[0] == "shoot.json: dvr-probe inventory, 2 clips, 1 not probed, 1 not footage"

    def test_one_clip_is_one_clip(self) -> None:
        assert inventory_view(CLIP.entry())[0] == (
            "shoot.json: dvr-probe inventory, 1 clip, 0 not probed, 0 not footage"
        )

    def test_a_clip_is_a_line_with_its_length_rate_sound_and_file(self) -> None:
        assert inventory_view(CLIP.entry()) == [
            "shoot.json: dvr-probe inventory, 1 clip, 0 not probed, 0 not footage",
            "",
            "clips:",
            "  A001_C003  41.2 s  30 fps  audio  /shoot/A001_C003.mov",
        ]

    def test_the_columns_of_the_clips_line_up(self) -> None:
        lines = inventory_view(CLIP.entry(), SILENT.entry())

        assert lines[3:] == [
            "  A001_C003  41.2 s  30 fps  audio     /shoot/A001_C003.mov",
            "  B2         12 s    25 fps  no audio  /shoot/B2.mov",
        ]

    def test_what_is_not_known_of_a_clip_is_a_dash(self) -> None:
        assert bare(Clip(id="a", file="a.mov", duration_s=2.0))[3] == "  a  2 s  -  -  a.mov"

    def test_the_files_that_gave_no_clip_are_told_with_the_reason(self) -> None:
        lines = inventory_view(CLIP.entry(), unprobed("/shoot/gone.mov", "gone"), STILL.entry())

        assert lines[5:] == [
            "not probed, so not a clip:",
            "  /shoot/gone.mov: not probed: gone",
            "",
            "not footage, so not a clip:",
            "  /shoot/title.png: a still picture",
        ]

    def test_a_section_with_nothing_in_it_is_left_out(self) -> None:
        lines = inventory_view(unprobed("/shoot/gone.mov", "gone"))

        assert [line for line in lines if line.endswith(":") or "so not" in line] == [
            "not probed, so not a clip:"
        ]

    def test_a_plain_list_says_why_once_and_lists_the_files_under_it(self) -> None:
        lines = inventory_text(read_inventory("/shoot/a.mov\n/shoot/b.mov"), "list.txt").split("\n")

        assert lines == [
            "list.txt: plain list inventory, 0 clips, 2 not probed, 0 not footage",
            "",
            "not probed, so not a clip:",
            "  a plain list carries no duration; probe the file with `dvr-probe --json`",
            "    /shoot/a.mov",
            "    /shoot/b.mov",
        ]

    def test_an_inventory_by_hand_with_two_reasons_lists_each_file_with_its_own(self) -> None:
        inventory = Inventory(
            "dvr-probe", (), (LeftOut("a.mov", "one"), LeftOut("b.mov", "two")), ()
        )

        assert inventory_text(inventory, "x.json").split("\n")[3:] == [
            "  a.mov: one",
            "  b.mov: two",
        ]

    @pytest.mark.parametrize("source", ["", "  "])
    def test_a_view_without_a_source_is_refused(self, source: str) -> None:
        with pytest.raises(ValueError, match="source must be a non-empty text"):
            inventory_text(read_inventory("a.mov"), source)


class TestTranscript:
    def test_the_headline_names_the_source_the_kind_the_counts_and_the_end(self) -> None:
        lines = transcript_view(
            segment_json(0, 1.5, "a b", word_json("a", 0, 0.5), word_json("b", 1, 1.5)),
            segment_json(2, 4.25, "c"),
        )

        assert lines[0] == "talk.json: json, 2 segments, 2 timed words, ends at 4.25 s"

    def test_one_segment_and_one_word_are_not_plural(self) -> None:
        lines = transcript_view(segment_json(0, 1, "a", word_json("a", 0, 1)))

        assert lines[0] == "talk.json: json, 1 segment, 1 timed word, ends at 1 s"

    def test_a_segment_is_a_line_with_its_number_times_and_text(self) -> None:
        assert transcript_view(segment_json(1, 2.5, "Hello there")) == [
            "talk.json: json, 1 segment, 0 timed words, ends at 2.5 s",
            "",
            "1  1.000 - 2.500  Hello there",
        ]

    def test_the_numbers_and_times_line_up_to_the_widest(self) -> None:
        segments = [segment_json(index, index + 0.5, f"s{index}") for index in range(1, 11)]
        segments.append(segment_json(100, 123.456, "late"))

        rows = transcript_view(*segments)[2:]

        assert (rows[0], rows[9], rows[10]) == (
            " 1    1.000 -   1.500  s1",
            "10   10.000 -  10.500  s10",
            "11  100.000 - 123.456  late",
        )

    def test_the_whole_text_of_a_long_segment_is_shown(self) -> None:
        said = "word " * 80

        assert transcript_view(segment_json(0, 1, said))[2].endswith(said.strip())

    def test_a_segment_with_no_text_leaves_no_blanks_at_the_end_of_its_line(self) -> None:
        assert transcript_view(segment_json(0, 1, ""))[2] == "1  0.000 - 1.000"

    def test_a_transcript_with_no_segments_says_the_file_holds_no_speech(self) -> None:
        assert transcript_text(read_transcript("[]"), "silent.json") == (
            "silent.json: json, 0 segments, 0 timed words, ends at 0 s\nthe file holds no speech"
        )

    @pytest.mark.parametrize("source", ["", "  "])
    def test_a_view_without_a_source_is_refused(self, source: str) -> None:
        with pytest.raises(ValueError, match="source must be a non-empty text"):
            transcript_text(read_transcript("[]"), source)
