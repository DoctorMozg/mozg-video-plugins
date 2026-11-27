"""The file-system helpers of dvr-prepare: bounded reads, hashes and free space."""

from __future__ import annotations

import errno
import hashlib
import inspect
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
from dvrkit.cli_io import MAX_JSON_BYTES
from dvrkit.prepare_io import PrepareInputError, Sha256Hasher, free_bytes, read_bounded
from dvrkit.prepare_model import PATH_LIMIT

EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
ABC_SHA256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class TestSha256Hasher:
    @pytest.mark.parametrize(
        ("content", "digest"), [(b"", EMPTY_SHA256), (b"abc", ABC_SHA256)], ids=["empty", "abc"]
    )
    def test_it_gives_the_standard_digest_in_lowercase_hex(
        self, tmp_path: Path, content: bytes, digest: str
    ) -> None:
        path = tmp_path / "f.bin"
        path.write_bytes(content)

        assert Sha256Hasher().hash_file(path) == digest

    def test_it_reads_a_file_larger_than_any_block_it_could_read_at_once(
        self, tmp_path: Path
    ) -> None:
        content = os.urandom(3 * 2**20 + 17)
        path = tmp_path / "big.bin"
        path.write_bytes(content)

        assert Sha256Hasher().hash_file(path) == hashlib.sha256(content).hexdigest()

    def test_it_reads_a_file_with_spaces_and_unicode_in_its_name(self, tmp_path: Path) -> None:
        path = tmp_path / "кадр 1 é.mov"
        path.write_bytes(b"abc")

        assert Sha256Hasher().hash_file(path) == ABC_SHA256

    def test_two_files_with_one_content_have_one_digest_and_a_changed_byte_changes_it(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "a").write_bytes(b"abc")
        (tmp_path / "b").write_bytes(b"abc")
        (tmp_path / "c").write_bytes(b"abd")
        hasher = Sha256Hasher()

        assert hasher.hash_file(tmp_path / "a") == hasher.hash_file(tmp_path / "b")
        assert hasher.hash_file(tmp_path / "a") != hasher.hash_file(tmp_path / "c")

    def test_a_missing_file_is_the_error_of_the_file_system(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            Sha256Hasher().hash_file(tmp_path / "gone.mov")

    def test_a_folder_is_the_error_of_the_file_system(self, tmp_path: Path) -> None:
        with pytest.raises(IsADirectoryError):
            Sha256Hasher().hash_file(tmp_path)


class TestReadBounded:
    def test_it_gives_the_bytes_of_a_file(self, tmp_path: Path) -> None:
        path = tmp_path / "m.json"
        path.write_bytes(b'{"a": 1}')

        assert read_bounded(path, "the manifest") == b'{"a": 1}'

    def test_an_empty_file_is_empty_bytes(self, tmp_path: Path) -> None:
        path = tmp_path / "m.json"
        path.write_bytes(b"")

        assert read_bounded(path, "the manifest") == b""

    @pytest.mark.parametrize(("size", "fits"), [(9, True), (10, True), (11, False)])
    def test_a_file_of_exactly_the_limit_is_read_and_one_byte_more_is_not(
        self, tmp_path: Path, size: int, fits: bool
    ) -> None:
        path = tmp_path / "m.json"
        path.write_bytes(b"x" * size)

        if fits:
            assert len(read_bounded(path, "the manifest", limit=10)) == size
        else:
            with pytest.raises(PrepareInputError, match="is larger than 10 B"):
                read_bounded(path, "the manifest", limit=10)

    def test_the_default_limit_is_the_one_all_json_readers_share(self) -> None:
        assert inspect.signature(read_bounded).parameters["limit"].default == MAX_JSON_BYTES

    def test_the_size_in_the_message_is_in_the_unit_a_person_reads(self, tmp_path: Path) -> None:
        path = tmp_path / "m.json"
        path.write_bytes(b"x" * (2 * 2**20 + 1))

        with pytest.raises(PrepareInputError, match=r"is larger than 2\.0 MiB"):
            read_bounded(path, "the manifest", limit=2 * 2**20)

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(PrepareInputError) as caught:
            read_bounded(tmp_path / "m.json", "the manifest")

        assert str(caught.value) == f"the manifest {str(tmp_path / 'm.json')!r} does not exist"

    def test_a_folder_is_named_as_one(self, tmp_path: Path) -> None:
        with pytest.raises(PrepareInputError, match="is a folder, not a file"):
            read_bounded(tmp_path, "the manifest")

    def test_a_pipe_is_refused_before_it_could_block_the_read(self, tmp_path: Path) -> None:
        pipe = tmp_path / "pipe"
        os.mkfifo(pipe)

        with pytest.raises(PrepareInputError, match="is not a regular file; a pipe could block"):
            read_bounded(pipe, "the manifest")

    def test_a_link_to_a_file_is_followed(self, tmp_path: Path) -> None:
        (tmp_path / "real.json").write_bytes(b"{}")
        (tmp_path / "link.json").symlink_to("real.json")

        assert read_bounded(tmp_path / "link.json", "the manifest") == b"{}"

    def test_a_link_to_nothing_is_a_missing_file(self, tmp_path: Path) -> None:
        (tmp_path / "link.json").symlink_to("nothing.json")

        with pytest.raises(PrepareInputError, match="does not exist"):
            read_bounded(tmp_path / "link.json", "the manifest")

    def test_a_file_that_cannot_be_inspected_is_reported_with_the_reason(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            raise PermissionError(errno.EACCES, "Permission denied")

        monkeypatch.setattr(Path, "stat", refuse)

        with pytest.raises(PrepareInputError, match=r"cannot be read \(Permission denied\)"):
            read_bounded(tmp_path / "m.json", "the manifest")

    def test_a_file_that_cannot_be_opened_is_reported_with_the_reason(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "m.json"
        path.write_bytes(b"{}")

        def refuse(self: Path, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
            raise PermissionError(errno.EACCES, "Permission denied")

        monkeypatch.setattr(Path, "open", refuse)

        with pytest.raises(PrepareInputError, match=r"cannot be read \(Permission denied\)"):
            read_bounded(path, "the manifest")

    def test_a_hostile_name_stays_on_one_clipped_line(self, tmp_path: Path) -> None:
        name = "evil\n" + "x" * 300

        with pytest.raises(PrepareInputError) as caught:
            read_bounded(tmp_path / name, "the manifest")

        assert "\n" not in str(caught.value)
        assert len(str(caught.value)) < PATH_LIMIT + 100

    @pytest.mark.parametrize("path", ["m.json", None, 5], ids=repr)
    def test_a_path_that_is_no_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            read_bounded(path, "the manifest")  # type: ignore[arg-type]

    @pytest.mark.parametrize("what", ["", "  ", None], ids=repr)
    def test_a_missing_name_for_the_message_is_refused(self, tmp_path: Path, what: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="what must be a non-empty text"):
            read_bounded(tmp_path / "m.json", what)

    @pytest.mark.parametrize(
        "limit", [0, -1, float("nan"), float("inf"), True, "10", None], ids=repr
    )
    def test_a_limit_that_is_no_positive_number_is_refused(
        self,
        tmp_path: Path,
        limit: Any,  # noqa: ANN401
    ) -> None:
        with pytest.raises(ValueError, match="limit must be a positive number"):
            read_bounded(tmp_path / "m.json", "the manifest", limit=limit)


class TestFreeBytes:
    def test_it_asks_the_folder_when_it_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[Path] = []

        def usage(path: Path) -> shutil._ntuple_diskusage:
            asked.append(path)
            return shutil._ntuple_diskusage(100, 40, 60)

        monkeypatch.setattr(shutil, "disk_usage", usage)

        assert free_bytes(tmp_path) == 60
        assert asked == [tmp_path]

    def test_it_asks_the_nearest_folder_that_exists_when_the_target_is_not_made_yet(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[Path] = []

        def usage(path: Path) -> shutil._ntuple_diskusage:
            asked.append(path)
            return shutil._ntuple_diskusage(100, 40, 60)

        monkeypatch.setattr(shutil, "disk_usage", usage)

        assert free_bytes(tmp_path / "a" / "b" / "prepared") == 60
        assert asked == [tmp_path]

    def test_a_link_to_nothing_is_skipped_like_a_missing_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "out").symlink_to(tmp_path / "nowhere")
        asked: list[Path] = []

        def usage(path: Path) -> shutil._ntuple_diskusage:
            asked.append(path)
            return shutil._ntuple_diskusage(1, 1, 1)

        monkeypatch.setattr(shutil, "disk_usage", usage)

        free_bytes(tmp_path / "out")

        assert asked == [tmp_path]

    def test_the_real_figure_is_a_whole_number_of_bytes(self, tmp_path: Path) -> None:
        found = free_bytes(tmp_path / "later")

        assert isinstance(found, int)
        assert found >= 0

    def test_a_file_system_that_does_not_answer_gives_none_and_a_warning(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def broken(path: Path) -> None:
            raise OSError(errno.EIO, "Input/output error")

        monkeypatch.setattr(shutil, "disk_usage", broken)

        assert free_bytes(tmp_path) is None
        assert "free space of" in caplog.text
        assert "Input/output error" in caplog.text
