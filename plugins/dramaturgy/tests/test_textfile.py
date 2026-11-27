"""Reading text files: the size cap, the encoding and which error a refusal becomes."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.textfile import decode_utf8, read_capped


class Refused(Exception):
    """Stands for the error type a reader chooses for its callers."""


WriteFile = Callable[[bytes], Path]
NON_ASCII = "\N{CYRILLIC CAPITAL LETTER KA}\N{LATIN SMALL LETTER E WITH ACUTE}"


@pytest.fixture
def write_file(tmp_path: Path) -> WriteFile:
    def write(content: bytes) -> Path:
        path = tmp_path / "script.fountain"
        path.write_bytes(content)
        return path

    return write


class TestReadCapped:
    def test_a_file_within_the_cap_is_read_whole(self, write_file: WriteFile) -> None:
        assert read_capped(write_file(b"INT. HALL"), "script", 9, Refused) == b"INT. HALL"

    def test_an_empty_file_is_read_as_no_bytes(self, write_file: WriteFile) -> None:
        assert read_capped(write_file(b""), "script", 1, Refused) == b""

    def test_one_byte_over_the_cap_is_refused_in_the_readers_own_error(
        self, write_file: WriteFile
    ) -> None:
        path = write_file(b"INT. HALL")

        with pytest.raises(Refused, match=re.escape(f"script is larger than 8 bytes: {path}")):
            read_capped(path, "script", 8, Refused)

    def test_a_file_far_over_the_cap_is_refused_after_reading_one_byte_past_it(
        self, write_file: WriteFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_file(b"x" * 100_000)
        asked: list[int] = []

        class Handle:
            def __enter__(self) -> Handle:
                return self

            def __exit__(self, *exc: object) -> None:
                return None

            def read(self, size: int) -> bytes:
                asked.append(size)
                return b"x" * size

        monkeypatch.setattr(Path, "open", lambda self, mode="r": Handle())

        with pytest.raises(Refused, match="larger than 5 bytes"):
            read_capped(path, "script", 5, Refused)

        assert asked == [6]

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        path = tmp_path / "absent.fountain"

        with pytest.raises(FileNotFoundError, match=re.escape(f"script not found: {path}")):
            read_capped(path, "script", 10, Refused)

    def test_a_folder_is_not_a_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match=re.escape(f"script is not a file: {tmp_path}")):
            read_capped(tmp_path, "script", 10, Refused)


class TestDecodeUtf8:
    @pytest.mark.parametrize(
        ("data", "text"),
        [
            (b"", ""),
            (b"INT. HALL", "INT. HALL"),
            (NON_ASCII.encode(), NON_ASCII),
            (b"\xef\xbb\xbfINT.", "\N{ZERO WIDTH NO-BREAK SPACE}INT."),
        ],
    )
    def test_utf8_comes_back_as_text_and_a_byte_order_mark_is_kept(
        self, data: bytes, text: str
    ) -> None:
        assert decode_utf8(data, "script", Path("s.fountain"), Refused) == text

    def test_other_bytes_are_refused_with_the_place_and_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = Path("s.fountain")

        with (
            caplog.at_level(logging.WARNING, logger="dramakit.textfile"),
            pytest.raises(
                Refused,
                match=re.escape(
                    "script s.fountain is not UTF-8 text: invalid start byte at byte 4"
                ),
            ),
        ):
            decode_utf8(b"INT.\xff", "script", path, Refused)

        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert "s.fountain" in caplog.text
