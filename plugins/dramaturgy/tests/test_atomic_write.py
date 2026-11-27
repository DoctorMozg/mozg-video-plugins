"""The shared file writer: a file is replaced whole, synced first, and never left half done."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError

FileNames = Callable[[Path], list[str]]


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "out.txt"


@pytest.fixture
def names() -> FileNames:
    return lambda folder: sorted(each.name for each in folder.iterdir())


def failing_replace(source: object, destination: object) -> None:
    raise OSError(28, "No space left on device")


def interrupted_replace(source: object, destination: object) -> None:
    raise KeyboardInterrupt


class TestWhatIsWritten:
    def test_a_new_file_gets_the_text(self, target: Path) -> None:
        write_text_atomically(target, "line one\nline two\n")

        assert target.read_text(encoding="utf-8") == "line one\nline two\n"

    def test_a_file_that_is_there_is_replaced_whole(self, target: Path) -> None:
        target.write_text("a much longer text than the new one", encoding="utf-8")

        write_text_atomically(target, "short")

        assert target.read_text(encoding="utf-8") == "short"

    def test_an_empty_text_makes_an_empty_file(self, target: Path) -> None:
        write_text_atomically(target, "")

        assert target.read_bytes() == b""

    def test_line_ends_and_other_alphabets_are_written_as_given(self, target: Path) -> None:
        write_text_atomically(target, "Проверить темп\r\n")

        assert target.read_bytes() == "Проверить темп\r\n".encode()

    def test_the_mode_of_a_file_that_is_replaced_is_kept(self, target: Path) -> None:
        target.write_text("old", encoding="utf-8")
        target.chmod(0o640)

        write_text_atomically(target, "new")

        assert stat.S_IMODE(target.stat().st_mode) == 0o640

    def test_a_link_is_replaced_by_a_file_and_the_target_stays(self, tmp_path: Path) -> None:
        real = tmp_path / "real.txt"
        real.write_text("old", encoding="utf-8")
        link = tmp_path / "link.txt"
        link.symlink_to(real)

        write_text_atomically(link, "new")

        assert (real.read_text(encoding="utf-8"), link.is_symlink()) == ("old", False)
        assert link.read_text(encoding="utf-8") == "new"

    def test_nothing_but_the_file_is_left_in_the_folder(
        self, target: Path, tmp_path: Path, names: FileNames
    ) -> None:
        write_text_atomically(target, "text")

        assert names(tmp_path) == ["out.txt"]


class TestHowItIsWritten:
    def test_the_text_goes_through_a_temporary_file_in_the_same_folder(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        moves: list[tuple[Path, Path]] = []
        real_replace = os.replace

        def spy(source: Path, destination: Path) -> None:
            moves.append((Path(source), Path(destination)))
            real_replace(source, destination)

        monkeypatch.setattr("dramakit.atomic_write.os.replace", spy)

        write_text_atomically(target, "new")

        [(source, destination)] = moves
        assert (source.parent, destination, source.name.startswith(".out.txt.")) == (
            target.parent,
            target,
            True,
        )

    def test_the_data_reaches_the_disk_before_the_file_is_replaced(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[str] = []
        real_replace = os.replace

        def replace(source: Path, destination: Path) -> None:
            events.append("replace")
            real_replace(source, destination)

        monkeypatch.setattr(
            "dramakit.atomic_write.os.fsync", lambda descriptor: events.append("fsync")
        )
        monkeypatch.setattr("dramakit.atomic_write.os.replace", replace)

        write_text_atomically(target, "new")

        assert events == ["fsync", "replace"]


class TestWhenSomethingGoesWrong:
    def test_a_folder_that_is_not_there_is_refused_with_the_path(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing" / "out.txt"

        with pytest.raises(DramaError, match=f"cannot write {missing}"):
            write_text_atomically(missing, "text")

    def test_text_a_file_cannot_hold_is_refused_and_the_old_file_stays(
        self, target: Path, tmp_path: Path, names: FileNames
    ) -> None:
        target.write_text("kept", encoding="utf-8")

        with pytest.raises(DramaError, match="the text is not UTF-8"):
            write_text_atomically(target, "a lone surrogate: \ud800")

        assert target.read_text(encoding="utf-8") == "kept"
        assert names(tmp_path) == ["out.txt"]

    @pytest.mark.parametrize("text", [None, b"bytes", 7])
    def test_text_that_is_not_a_string_is_refused_before_anything_is_written(
        self, target: Path, tmp_path: Path, text: object
    ) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            write_text_atomically(target, cast(str, text))

        assert list(tmp_path.iterdir()) == []

    def test_a_directory_in_the_way_is_refused_and_leaves_no_temporary_file(
        self, tmp_path: Path, names: FileNames
    ) -> None:
        taken = tmp_path / "taken"
        (taken / "inside").mkdir(parents=True)

        with pytest.raises(DramaError, match=f"cannot write {taken}"):
            write_text_atomically(taken, "text")

        assert names(tmp_path) == ["taken"]

    def test_a_failed_replace_names_the_reason_and_leaves_the_old_file_alone(
        self,
        target: Path,
        tmp_path: Path,
        names: FileNames,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        target.write_text("old", encoding="utf-8")
        monkeypatch.setattr("dramakit.atomic_write.os.replace", failing_replace)

        with pytest.raises(DramaError, match="No space left on device"):
            write_text_atomically(target, "new")

        assert (target.read_text(encoding="utf-8"), names(tmp_path)) == ("old", ["out.txt"])

    def test_a_failed_write_of_a_new_file_leaves_nothing_behind(
        self,
        target: Path,
        tmp_path: Path,
        names: FileNames,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("dramakit.atomic_write.os.replace", failing_replace)

        with pytest.raises(DramaError, match="cannot write"):
            write_text_atomically(target, "new")

        assert names(tmp_path) == []

    def test_an_interrupt_is_not_swallowed_and_leaves_no_temporary_file(
        self,
        target: Path,
        tmp_path: Path,
        names: FileNames,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("dramakit.atomic_write.os.replace", interrupted_replace)

        with pytest.raises(KeyboardInterrupt):
            write_text_atomically(target, "new")

        assert names(tmp_path) == []
