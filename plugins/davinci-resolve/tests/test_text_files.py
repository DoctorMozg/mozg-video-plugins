"""Optional text files: a file that is not there is an answer, one that cannot be read is not."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dvrkit.text_files import read_optional_text


class TestReadOptionalText:
    def test_the_text_of_a_file_comes_back_as_utf8(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"name": "Ünïcode ✓"}\n', encoding="utf-8")
        assert read_optional_text(path) == '{"name": "Ünïcode ✓"}\n'

    def test_an_empty_file_is_empty_text_and_not_missing(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.json"
        path.write_text("")
        assert read_optional_text(path) == ""

    @pytest.mark.parametrize("relative", ["absent.json", "no/such/folder/absent.json"])
    def test_a_file_that_is_not_there_is_none(self, tmp_path: Path, relative: str) -> None:
        assert read_optional_text(tmp_path / relative) is None

    def test_a_folder_is_an_error_and_not_a_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(IsADirectoryError):
            read_optional_text(tmp_path)

    def test_a_file_in_the_place_of_a_folder_is_an_error(self, tmp_path: Path) -> None:
        (tmp_path / "claude").write_text("x")
        with pytest.raises(NotADirectoryError):
            read_optional_text(tmp_path / "claude" / "settings.json")

    def test_bytes_that_are_not_utf8_are_an_error(self, tmp_path: Path) -> None:
        path = tmp_path / "binary.json"
        path.write_bytes(b"\xff\xfe\x00")
        with pytest.raises(UnicodeDecodeError):
            read_optional_text(path)

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads files whatever their mode")
    def test_a_file_that_may_not_be_read_is_an_error(self, tmp_path: Path) -> None:
        path = tmp_path / "private.json"
        path.write_text("{}")
        path.chmod(0)
        with pytest.raises(PermissionError):
            read_optional_text(path)
