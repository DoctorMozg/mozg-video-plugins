"""Staging, placing and checking files: nothing is replaced and nothing half-written stays."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
from pathlib import Path
from typing import NamedTuple

import pytest
from dvrkit import testmedia_files
from dvrkit.testmedia_files import (
    MIN_FREE_BYTES,
    free_bytes,
    place_without_replacing,
    refuse_taken,
    require_room,
    require_written,
    sha256_of,
    write_text_once,
)
from dvrkit.testmedia_kinds import ClipError
from testmedia_docs import leftovers, sealed_folder

LOGGER = "dvrkit.testmedia_files"
ROOMY = 2 * MIN_FREE_BYTES


class DiskUsage(NamedTuple):
    total: int
    used: int
    free: int


def locked_out(source: object, destination: object) -> None:
    raise PermissionError(1, "Operation not permitted")


def opening_forbidden(self: Path, mode: str = "r") -> None:
    raise PermissionError(13, "Permission denied", str(self))


class FullDisk:
    """A file that was created and then cannot take a single byte."""

    def __init__(self, path: Path) -> None:
        path.touch()

    def __enter__(self) -> FullDisk:
        return self

    def __exit__(self, *details: object) -> None:
        return None

    def write(self, data: bytes) -> int:
        raise OSError(28, "No space left on device")


class TestFreeBytes:
    def test_the_real_free_space_is_a_positive_whole_number_of_bytes(self, tmp_path: Path) -> None:
        free = free_bytes(tmp_path)

        assert isinstance(free, int)
        assert free > 0

    def test_a_folder_that_is_gone_cannot_be_asked(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            free_bytes(tmp_path / "gone")


class TestRequireRoom:
    @pytest.mark.parametrize("free", [MIN_FREE_BYTES, MIN_FREE_BYTES + 1, 10**15])
    def test_one_gibibyte_free_or_more_is_enough(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, free: int
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)

        require_room(tmp_path, lambda folder: free)

        assert caplog.records == []

    @pytest.mark.parametrize(
        ("free", "shown"),
        [(MIN_FREE_BYTES - 1, "1.00"), (500 << 20, "0.49"), (0, "0.00")],
    )
    def test_less_than_one_gibibyte_free_is_refused_with_the_number(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, free: int, shown: str
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)

        with pytest.raises(ClipError) as raised:
            require_room(tmp_path, lambda folder: free)

        assert str(raised.value) == (
            f"only {shown} GiB are free in {tmp_path}; at least 1 GiB is needed"
        )
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, f"refusing to write into {tmp_path}: {free} bytes are free")
        ]

    def test_the_space_is_asked_for_the_folder_given(self, tmp_path: Path) -> None:
        asked: list[Path] = []

        def free(folder: Path) -> int:
            asked.append(folder)
            return ROOMY

        require_room(tmp_path, free)

        assert asked == [tmp_path]

    def test_a_disk_that_cannot_be_asked_is_a_clip_error(self, tmp_path: Path) -> None:
        def broken(folder: Path) -> int:
            raise PermissionError(13, "Permission denied")

        with pytest.raises(ClipError) as raised:
            require_room(tmp_path, broken)

        assert str(raised.value) == (
            f"cannot read the free space of {tmp_path}: [Errno 13] Permission denied"
        )

    def test_without_a_stand_in_a_full_real_disk_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shutil, "disk_usage", lambda folder: DiskUsage(ROOMY, ROOMY, 0))

        with pytest.raises(ClipError, match=r"only 0\.00 GiB are free"):
            require_room(tmp_path)

    def test_without_a_stand_in_a_roomy_real_disk_is_enough(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        monkeypatch.setattr(shutil, "disk_usage", lambda folder: DiskUsage(ROOMY, 0, ROOMY))

        require_room(tmp_path)

        assert caplog.records == []

    @pytest.mark.parametrize("folder", [None, "/tmp", 5, b"/tmp"])
    def test_a_folder_that_is_no_path_is_a_caller_error(self, folder: object) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            require_room(folder, lambda path: ROOMY)  # type: ignore[arg-type]


class TestRefuseTaken:
    def test_a_free_name_in_a_real_folder_is_accepted_and_nothing_is_created(
        self, tmp_path: Path
    ) -> None:
        refuse_taken(tmp_path / "free.mp4")

        assert leftovers(tmp_path) == []

    def test_an_existing_file_is_refused(self, tmp_path: Path) -> None:
        taken = tmp_path / "taken.mp4"
        taken.write_bytes(b"x")

        with pytest.raises(ClipError) as raised:
            refuse_taken(taken)

        assert str(raised.value) == f"refusing to overwrite {taken}"

    def test_an_existing_folder_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "dir").mkdir()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            refuse_taken(tmp_path / "dir")

    def test_a_link_to_a_file_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "real").write_bytes(b"x")
        (tmp_path / "link").symlink_to(tmp_path / "real")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            refuse_taken(tmp_path / "link")

    def test_a_dangling_link_counts_as_taken(self, tmp_path: Path) -> None:
        (tmp_path / "link").symlink_to(tmp_path / "nowhere")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            refuse_taken(tmp_path / "link")

    def test_a_missing_folder_is_refused_with_its_name(self, tmp_path: Path) -> None:
        missing = tmp_path / "no" / "such"

        with pytest.raises(ClipError) as raised:
            refuse_taken(missing / "clip.mp4")

        assert str(raised.value) == f"the folder of clip.mp4 does not exist: {missing}"

    def test_a_folder_that_is_a_file_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "plain").write_bytes(b"")

        with pytest.raises(ClipError, match="does not exist"):
            refuse_taken(tmp_path / "plain" / "clip.mp4")

    @pytest.mark.parametrize("path", [None, "x", 5, b"x"])
    def test_a_name_that_is_no_path_is_a_caller_error(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            refuse_taken(path)  # type: ignore[arg-type]


class TestPlaceWithoutReplacing:
    def test_the_target_gets_the_bytes_and_the_staging_file_stays_for_the_caller(
        self, tmp_path: Path
    ) -> None:
        partial = tmp_path / "a.part"
        partial.write_bytes(b"content")

        place_without_replacing(partial, tmp_path / "a")

        assert (tmp_path / "a").read_bytes() == b"content"
        assert leftovers(tmp_path) == ["a", "a.part"]

    def test_a_taken_target_is_refused_and_keeps_its_bytes(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        partial = tmp_path / "a.part"
        partial.write_bytes(b"mine")
        (tmp_path / "a").write_bytes(b"theirs")

        with pytest.raises(ClipError) as raised:
            place_without_replacing(partial, tmp_path / "a")

        assert str(raised.value) == f"refusing to overwrite {tmp_path / 'a'}"
        assert (tmp_path / "a").read_bytes() == b"theirs"
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, f"{tmp_path / 'a'} was taken while a.part was being written")
        ]

    def test_another_failure_of_the_filesystem_is_a_clip_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        partial = tmp_path / "a.part"
        partial.write_bytes(b"mine")
        monkeypatch.setattr(os, "link", locked_out)

        with pytest.raises(ClipError) as raised:
            place_without_replacing(partial, tmp_path / "a")

        assert str(raised.value) == (
            f"cannot place the file at {tmp_path / 'a'}: [Errno 1] Operation not permitted"
        )

    def test_a_staging_file_that_is_gone_is_a_clip_error(self, tmp_path: Path) -> None:
        with pytest.raises(ClipError, match=r"cannot place the file at .*No such file"):
            place_without_replacing(tmp_path / "gone.part", tmp_path / "a")

    @pytest.mark.parametrize(
        ("partial", "target", "name"),
        [
            ("x", Path("/tmp/a"), "partial"),
            (None, Path("/tmp/a"), "partial"),
            (Path("/tmp/a.part"), "x", "target"),
            (Path("/tmp/a.part"), 5, "target"),
        ],
    )
    def test_arguments_that_are_no_paths_are_caller_errors(
        self, partial: object, target: object, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a Path"):
            place_without_replacing(partial, target)  # type: ignore[arg-type]


class TestWriteTextOnce:
    def test_the_text_appears_at_the_target_and_nothing_else_is_left(self, tmp_path: Path) -> None:
        write_text_once(tmp_path / "a.json", "{}\n")

        assert leftovers(tmp_path) == ["a.json"]
        assert (tmp_path / "a.json").read_bytes() == b"{}\n"

    @pytest.mark.parametrize(
        "text",
        ["", "ünï côde — ok\n", "line one\r\nline two\n", "x" * 5_000_000],
        ids=["empty", "unicode", "windows newlines", "five megabytes"],
    )
    def test_the_bytes_are_the_text_in_utf8_exactly(self, tmp_path: Path, text: str) -> None:
        write_text_once(tmp_path / "a.txt", text)

        assert (tmp_path / "a.txt").read_bytes() == text.encode("utf-8")

    def test_an_existing_target_is_never_replaced(self, tmp_path: Path) -> None:
        (tmp_path / "a.txt").write_bytes(b"precious")

        with pytest.raises(
            ClipError, match=re.escape(f"refusing to overwrite {tmp_path / 'a.txt'}")
        ):
            write_text_once(tmp_path / "a.txt", "new")

        assert leftovers(tmp_path) == ["a.txt"]
        assert (tmp_path / "a.txt").read_bytes() == b"precious"

    def test_a_staging_file_of_someone_else_is_not_touched(self, tmp_path: Path) -> None:
        (tmp_path / "a.txt.part").write_bytes(b"theirs")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            write_text_once(tmp_path / "a.txt", "new")

        assert leftovers(tmp_path) == ["a.txt.part"]
        assert (tmp_path / "a.txt.part").read_bytes() == b"theirs"

    def test_a_dangling_link_as_target_counts_as_taken(self, tmp_path: Path) -> None:
        (tmp_path / "a.txt").symlink_to(tmp_path / "nowhere")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            write_text_once(tmp_path / "a.txt", "new")

        assert not (tmp_path / "nowhere").exists()

    def test_a_missing_folder_is_named_by_the_target_and_not_the_staging_file(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(ClipError) as raised:
            write_text_once(tmp_path / "no" / "a.txt", "new")

        assert str(raised.value) == f"the folder of a.txt does not exist: {tmp_path / 'no'}"

    def test_a_taken_target_is_refused_before_any_file_is_opened(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "a.txt").write_bytes(b"precious")
        monkeypatch.setattr(Path, "open", opening_forbidden)

        with pytest.raises(ClipError, match="refusing to overwrite"):
            write_text_once(tmp_path / "a.txt", "new")

    def test_a_staging_file_that_appears_after_the_check_is_left_alone(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "a.txt.part").write_bytes(b"theirs")
        monkeypatch.setattr(testmedia_files, "refuse_taken", lambda path: None)

        with pytest.raises(ClipError, match=r"cannot write .*a\.txt\.part"):
            write_text_once(tmp_path / "a.txt", "new")

        assert leftovers(tmp_path) == ["a.txt.part"]
        assert (tmp_path / "a.txt.part").read_bytes() == b"theirs"

    def test_a_staging_file_that_vanished_does_not_hide_the_real_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def vanishing(partial: Path, target: Path) -> None:
            partial.unlink()
            raise ClipError("the placement failed")

        monkeypatch.setattr(testmedia_files, "place_without_replacing", vanishing)

        with pytest.raises(ClipError, match="the placement failed"):
            write_text_once(tmp_path / "a.txt", "new")

        assert leftovers(tmp_path) == []

    def test_a_target_taken_while_writing_is_not_replaced(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_link = os.link

        def raced(source: Path, destination: Path) -> None:
            Path(destination).write_bytes(b"theirs")
            real_link(source, destination)

        monkeypatch.setattr(os, "link", raced)

        with pytest.raises(ClipError, match="refusing to overwrite"):
            write_text_once(tmp_path / "a.txt", "new")

        assert leftovers(tmp_path) == ["a.txt"]
        assert (tmp_path / "a.txt").read_bytes() == b"theirs"

    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes into any folder")
    def test_a_folder_that_cannot_be_written_is_a_clip_error_that_names_the_staging_file(
        self, tmp_path: Path
    ) -> None:
        with sealed_folder(tmp_path / "sealed") as sealed, pytest.raises(ClipError) as raised:
            write_text_once(sealed / "a.txt", "new")

        assert str(raised.value).startswith(f"cannot write {sealed / 'a.txt.part'}: ")
        assert leftovers(sealed) == []

    def test_a_disk_that_fills_up_leaves_nothing_behind(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(Path, "open", lambda self, mode="r": FullDisk(self))

        with pytest.raises(ClipError) as raised:
            write_text_once(tmp_path / "a.txt", "new")

        assert str(raised.value) == (
            f"cannot write {tmp_path / 'a.txt'}: [Errno 28] No space left on device"
        )
        assert leftovers(tmp_path) == []

    def test_text_that_cannot_be_encoded_is_a_caller_error_and_writes_nothing(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"the text for a\.txt cannot be written as UTF-8"):
            write_text_once(tmp_path / "a.txt", "broken \udc80 text")

        assert leftovers(tmp_path) == []

    @pytest.mark.parametrize("target", [None, "a.txt", 5])
    def test_a_target_that_is_no_path_is_a_caller_error(self, target: object) -> None:
        with pytest.raises(ValueError, match="target must be a Path"):
            write_text_once(target, "text")  # type: ignore[arg-type]

    @pytest.mark.parametrize("text", [None, b"bytes", 5, ["a"]])
    def test_a_text_that_is_no_text_is_a_caller_error(self, tmp_path: Path, text: object) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            write_text_once(tmp_path / "a.txt", text)  # type: ignore[arg-type]

        assert leftovers(tmp_path) == []


class TestRequireWritten:
    def test_a_file_with_content_passes(self, tmp_path: Path) -> None:
        (tmp_path / "a.part").write_bytes(b"x")

        require_written(tmp_path / "a.part", "a.mp4")

    def test_a_file_that_is_missing_is_refused_by_name(self, tmp_path: Path) -> None:
        with pytest.raises(ClipError, match=r"^ffmpeg finished but wrote no file for a\.mp4$"):
            require_written(tmp_path / "a.part", "a.mp4")

    def test_a_file_that_is_empty_is_refused_by_name(self, tmp_path: Path) -> None:
        (tmp_path / "a.part").write_bytes(b"")

        with pytest.raises(ClipError, match=r"^ffmpeg finished but wrote no file for a\.mp4$"):
            require_written(tmp_path / "a.part", "a.mp4")

    def test_a_path_that_is_no_path_is_a_caller_error(self) -> None:
        with pytest.raises(ValueError, match="partial must be a Path"):
            require_written("a.part", "a.mp4")  # type: ignore[arg-type]

    @pytest.mark.parametrize("name", ["", "  ", None])
    def test_a_name_that_is_no_text_is_a_caller_error(self, tmp_path: Path, name: object) -> None:
        with pytest.raises(ValueError, match="name must be a non-empty text"):
            require_written(tmp_path / "a.part", name)  # type: ignore[arg-type]


class TestSha256Of:
    @pytest.mark.parametrize(
        ("content", "digest"),
        [
            (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        ],
    )
    def test_the_digest_is_the_known_one(self, tmp_path: Path, content: bytes, digest: str) -> None:
        (tmp_path / "f").write_bytes(content)

        assert sha256_of(tmp_path / "f") == digest

    def test_a_file_of_many_read_blocks_is_hashed_whole(self, tmp_path: Path) -> None:
        content = bytes(range(256)) * 40_001
        (tmp_path / "f").write_bytes(content)

        assert sha256_of(tmp_path / "f") == hashlib.sha256(content).hexdigest()

    def test_a_file_that_is_gone_is_not_hidden(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            sha256_of(tmp_path / "gone")

    @pytest.mark.parametrize("path", [None, "f", 5])
    def test_a_path_that_is_no_path_is_a_caller_error(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            sha256_of(path)  # type: ignore[arg-type]
