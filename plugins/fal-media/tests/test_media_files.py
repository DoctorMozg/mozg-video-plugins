"""The file helpers shared by uploads and plans: size checks, hashes, content types, pictures."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import pytest
from fal_exif_docs import jpeg, png
from falkit.media_files import (
    CHUNK_BYTES,
    CONTENT_TYPES,
    OCTET_STREAM,
    content_type_of,
    file_problem,
    read_picture,
    sha256_of,
)

MakeFile = Callable[[str, bytes | str], Path]


class CountingReader:
    """A file that notes how many bytes each read asked for."""

    def __init__(self, file: BinaryIO, sizes: list[int]) -> None:
        self._file = file
        self._sizes = sizes

    def read(self, size: int = -1) -> bytes:
        self._sizes.append(size)
        return self._file.read(size)

    def __enter__(self) -> CountingReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self._file.close()


class TestTheContentTypeOfAName:
    @pytest.mark.parametrize(("suffix", "content_type"), sorted(CONTENT_TYPES.items()))
    def test_each_suffix_of_the_table_gives_its_type(self, suffix: str, content_type: str) -> None:
        assert content_type_of(Path(f"/work/media{suffix}")) == content_type

    def test_the_table_names_a_picture_a_video_and_a_sound_type_each(self) -> None:
        assert {value.split("/")[0] for value in CONTENT_TYPES.values()} == {
            "image",
            "video",
            "audio",
        }

    @pytest.mark.parametrize("name", ["CLIP.MP4", "Clip.Mp4", "a.tar.mp4", "/x/y z/clip.mp4"])
    def test_the_case_of_the_suffix_and_the_folders_before_it_do_not_matter(
        self, name: str
    ) -> None:
        assert content_type_of(Path(name)) == "video/mp4"

    @pytest.mark.parametrize(
        "name", ["notes.txt", "clip", ".mp4", "clip.mp4.bak", "clip.", "a.JPG2"]
    )
    def test_a_name_whose_suffix_says_nothing_gives_the_generic_type(self, name: str) -> None:
        assert content_type_of(Path(name)) == OCTET_STREAM

    @pytest.mark.parametrize("path", ["clip.mp4", None, 5, b"clip.mp4"])
    def test_what_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path, got "):
            content_type_of(path)  # type: ignore[arg-type]


class TestWhatIsWrongWithAFile:
    def test_a_regular_file_inside_the_limit_has_no_problem(self, make_file: MakeFile) -> None:
        path = make_file("a.mp4", b"x" * 10)

        assert file_problem(path.stat(), 10) is None

    def test_a_folder_is_not_a_regular_file(self, tmp_path: Path) -> None:
        assert file_problem(tmp_path.stat(), 1000) == "is not a regular file"

    def test_a_pipe_is_not_a_regular_file(self, tmp_path: Path) -> None:
        pipe = tmp_path / "pipe.mp4"
        os.mkfifo(pipe)

        assert file_problem(pipe.stat(), 1000) == "is not a regular file"

    def test_an_empty_file_is_refused_because_fal_takes_one_byte_or_more(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("empty.mp4", b"")

        assert file_problem(path.stat(), 1000) == (
            "is empty, and fal takes a file of 1 byte or more"
        )

    def test_one_byte_is_enough(self, make_file: MakeFile) -> None:
        assert file_problem(make_file("one.mp4", b"x").stat(), 1000) is None

    def test_a_file_over_the_limit_is_refused_with_both_sizes(self, make_file: MakeFile) -> None:
        path = make_file("big.mp4", b"x" * 11)

        assert file_problem(path.stat(), 10) == (
            "is 11 bytes, over the limit of 10 bytes for a prepared upload"
        )


class TestTheHashOfAFile:
    @pytest.mark.parametrize(
        "size",
        [1, 100, CHUNK_BYTES - 1, CHUNK_BYTES, CHUNK_BYTES + 1, 2 * CHUNK_BYTES + 5],
    )
    def test_it_is_the_sha256_of_the_whole_file_whatever_its_size(
        self, make_file: MakeFile, size: int
    ) -> None:
        content = (bytes(range(256)) * (size // 256 + 1))[:size]
        path = make_file("clip.mp4", content)

        assert sha256_of(path) == (hashlib.sha256(content).hexdigest(), size)

    def test_an_empty_file_has_the_hash_of_nothing(self, make_file: MakeFile) -> None:
        assert sha256_of(make_file("empty.mp4", b"")) == (hashlib.sha256(b"").hexdigest(), 0)

    def test_the_same_bytes_under_two_names_have_one_hash(self, make_file: MakeFile) -> None:
        one, other = make_file("a/one.png", b"same bytes"), make_file("b/other.jpg", b"same bytes")

        assert sha256_of(one) == sha256_of(other)

    def test_one_changed_byte_changes_the_hash(self, make_file: MakeFile) -> None:
        one, other = make_file("one.png", b"same bytes"), make_file("other.png", b"same bytez")

        assert sha256_of(one)[0] != sha256_of(other)[0]

    def test_the_file_is_read_in_blocks_and_never_whole(
        self, make_file: MakeFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = make_file("clip.mp4", b"x" * (3 * CHUNK_BYTES))
        sizes: list[int] = []
        real_open = Path.open

        def counting_open(self: Path, mode: str = "r") -> CountingReader:
            return CountingReader(real_open(self, mode), sizes)  # type: ignore[arg-type]

        monkeypatch.setattr(Path, "open", counting_open)

        sha256_of(path)

        assert set(sizes) == {CHUNK_BYTES}

    def test_a_missing_file_is_an_os_error(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            sha256_of(tmp_path / "gone.mp4")

    def test_a_folder_is_an_os_error(self, tmp_path: Path) -> None:
        with pytest.raises(IsADirectoryError):
            sha256_of(tmp_path)

    @pytest.mark.parametrize("path", ["clip.mp4", None, 5])
    def test_what_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path, got "):
            sha256_of(path)  # type: ignore[arg-type]


class TestReadingAPicture:
    def test_a_jpeg_is_read_whole(self, make_file: MakeFile) -> None:
        data = jpeg()

        assert read_picture(make_file("a.jpg", data), 1000) == data

    def test_a_png_is_read_whole(self, make_file: MakeFile) -> None:
        data = png()

        assert read_picture(make_file("a.png", data), 1000) == data

    def test_the_bytes_decide_and_not_the_name(self, make_file: MakeFile) -> None:
        assert read_picture(make_file("a.mp4", png()), 1000) == png()
        assert read_picture(make_file("a.png", b"just text, no picture"), 1000) is None

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"\xff",
            b"\xff\xd8",
            b"\x89PNG\r\n\x1a",
            b"RIFF....WEBPVP8 ",
            b"GIF89a....",
            bytes(100),
        ],
        ids=["empty", "one byte", "half a jpeg mark", "short png mark", "webp", "gif", "zeros"],
    )
    def test_any_other_file_is_not_read_at_all(self, make_file: MakeFile, content: bytes) -> None:
        assert read_picture(make_file("x.bin", content), 1000) is None

    def test_a_file_that_is_only_the_mark_of_a_jpeg_is_a_jpeg(self, make_file: MakeFile) -> None:
        assert read_picture(make_file("a.jpg", b"\xff\xd8\xff"), 1000) == b"\xff\xd8\xff"

    def test_no_more_than_the_limit_is_read(self, make_file: MakeFile) -> None:
        data = jpeg()
        path = make_file("a.jpg", data)

        assert read_picture(path, 40) == data[:40]

    def test_the_limit_may_be_exactly_the_size_of_the_file(self, make_file: MakeFile) -> None:
        data = jpeg()

        assert read_picture(make_file("a.jpg", data), len(data)) == data

    @pytest.mark.parametrize("limit", [0, -1, 8.0, True, "100", None])
    def test_the_limit_is_a_whole_number_of_bytes_above_zero(
        self, make_file: MakeFile, limit: object
    ) -> None:
        path = make_file("a.jpg", jpeg())

        with pytest.raises(ValueError, match=r"^max_bytes must be a whole number, 1 or more"):
            read_picture(path, limit)  # type: ignore[arg-type]

    def test_a_limit_shorter_than_the_mark_of_a_jpeg_reads_part_of_the_mark_and_no_more(
        self, make_file: MakeFile
    ) -> None:
        path = make_file("a.jpg", jpeg())

        assert read_picture(path, 2) is None
        assert read_picture(path, 3) == b"\xff\xd8\xff"

    def test_a_limit_shorter_than_the_mark_of_a_png_reads_nothing(
        self, make_file: MakeFile
    ) -> None:
        assert read_picture(make_file("a.png", png()), 7) is None
        assert read_picture(make_file("b.png", png()), 8) == png()[:8]

    def test_a_missing_file_is_an_os_error(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            read_picture(tmp_path / "gone.jpg", 1000)

    @pytest.mark.parametrize("path", ["a.jpg", None, 5])
    def test_what_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match=r"^path must be a Path, got "):
            read_picture(path, 1000)  # type: ignore[arg-type]
