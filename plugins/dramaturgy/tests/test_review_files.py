"""The files a review command makes: JSON written whole and readable, folders made on the way."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dramakit.errors import DramaError
from dramakit.review_files import make_folder, write_json_file


class TestWriteJsonFile:
    def test_data_is_written_indented_with_a_closing_line_break(self, tmp_path: Path) -> None:
        write_json_file(tmp_path / "out.json", {"a": [1, 2]})

        assert (tmp_path / "out.json").read_text(encoding="utf-8") == (
            '{\n  "a": [\n    1,\n    2\n  ]\n}\n'
        )

    def test_characters_beyond_ascii_are_written_as_they_are(self, tmp_path: Path) -> None:
        write_json_file(tmp_path / "out.json", {"quote": "\N{LEFT DOUBLE QUOTATION MARK}Mist"})

        text = (tmp_path / "out.json").read_text(encoding="utf-8")

        assert "\N{LEFT DOUBLE QUOTATION MARK}Mist" in text
        assert json.loads(text) == {"quote": "\N{LEFT DOUBLE QUOTATION MARK}Mist"}

    def test_a_file_that_is_there_is_replaced_whole(self, tmp_path: Path) -> None:
        target = tmp_path / "out.json"
        target.write_text('{"much": "longer than the new data"}', encoding="utf-8")

        write_json_file(target, [])

        assert target.read_text(encoding="utf-8") == "[]\n"

    def test_a_folder_that_is_not_there_is_refused_with_the_path(self, tmp_path: Path) -> None:
        target = tmp_path / "missing" / "out.json"

        with pytest.raises(DramaError, match=f"cannot write {target}"):
            write_json_file(target, {})


class TestMakeFolder:
    def test_a_folder_and_the_ones_above_it_are_made(self, tmp_path: Path) -> None:
        make_folder(tmp_path / "round" / "r1")

        assert (tmp_path / "round" / "r1").is_dir()

    def test_a_folder_that_is_there_is_left_alone(self, tmp_path: Path) -> None:
        (tmp_path / "r1").mkdir()
        (tmp_path / "r1" / "kept.txt").write_text("kept", encoding="utf-8")

        make_folder(tmp_path / "r1")

        assert (tmp_path / "r1" / "kept.txt").read_text(encoding="utf-8") == "kept"

    def test_a_file_in_the_way_is_refused_with_the_path(self, tmp_path: Path) -> None:
        (tmp_path / "taken").write_text("text", encoding="utf-8")

        with pytest.raises(DramaError, match=f"cannot create {tmp_path / 'taken'}"):
            make_folder(tmp_path / "taken")
