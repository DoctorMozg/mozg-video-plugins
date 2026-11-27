"""How a footage file reaches a reader: the size cap, UTF-8 and the byte order mark."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from dramakit import footage_source
from dramakit.errors import DramaError
from dramakit.footage_source import read_source, source_text

MARK = "\N{ZERO WIDTH NO-BREAK SPACE}"
MARK_BYTES = b"\xef\xbb\xbf"


def stored(folder: Path, data: bytes) -> Path:
    path = folder / "sample.txt"
    path.write_bytes(data)
    return path


class TestSourceText:
    def test_the_mark_that_opens_the_text_is_dropped(self) -> None:
        assert source_text(MARK + "WEBVTT") == "WEBVTT"

    def test_only_the_first_of_two_marks_goes(self) -> None:
        assert source_text(MARK + MARK + "a") == MARK + "a"

    def test_a_mark_further_in_is_part_of_the_text(self) -> None:
        assert source_text("a" + MARK + "b") == "a" + MARK + "b"

    @pytest.mark.parametrize("text", ["", " \n lines \r\n", "[1, 2]"])
    def test_text_without_a_mark_comes_back_as_it_is(self, text: str) -> None:
        assert source_text(text) == text

    @pytest.mark.parametrize("value", [b"bytes", None, 3, ["a"]])
    def test_what_is_not_text_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            source_text(cast(str, value))


class TestReadSource:
    def test_the_text_of_the_file_comes_back(self, tmp_path: Path) -> None:
        path = stored(tmp_path, b"one\r\ntwo\n")

        assert read_source(path, "transcript file") == "one\r\ntwo\n"

    def test_text_that_is_not_ascii_is_read_as_utf8(self, tmp_path: Path) -> None:
        assert read_source(stored(tmp_path, "Привет, мир".encode()), "transcript file") == (
            "Привет, мир"
        )

    def test_the_mark_that_opens_the_file_is_dropped(self, tmp_path: Path) -> None:
        assert read_source(stored(tmp_path, MARK_BYTES + b"[]"), "inventory file") == "[]"

    def test_an_empty_file_is_empty_text(self, tmp_path: Path) -> None:
        assert read_source(stored(tmp_path, b""), "inventory file") == ""

    def test_a_file_of_the_largest_size_is_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(footage_source, "MAX_SOURCE_BYTES", 10)

        assert read_source(stored(tmp_path, b"0123456789"), "inventory file") == "0123456789"

    def test_a_file_one_byte_over_the_largest_size_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(footage_source, "MAX_SOURCE_BYTES", 10)

        with pytest.raises(DramaError, match="inventory file is larger than 10 bytes"):
            read_source(stored(tmp_path, b"0123456789a"), "inventory file")

    def test_a_file_that_is_not_utf8_is_refused_with_the_place_of_the_bad_byte(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(
            DramaError, match=r"transcript file .*sample\.txt is not UTF-8 text.*byte 2"
        ):
            read_source(stored(tmp_path, b"ok\xff"), "transcript file")

    def test_a_file_that_is_not_there_is_refused_with_its_path(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match=r"transcript file not found: .*gone\.srt"):
            read_source(tmp_path / "gone.srt", "transcript file")

    def test_a_folder_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="inventory file is not a file"):
            read_source(tmp_path, "inventory file")

    @pytest.mark.parametrize("what", ["", "   "])
    def test_a_nameless_kind_of_file_is_refused(self, tmp_path: Path, what: str) -> None:
        with pytest.raises(ValueError, match="what must be a non-empty text"):
            read_source(stored(tmp_path, b"x"), what)
