"""The queue file on disk: read whole, replaced whole, and never half written."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.errors import DramaError
from dramakit.queue_file import MAX_QUEUE_BYTES, read_queue_text, write_queue_text
from queue_docs import contents, written

FileNames = Callable[[Path], list[str]]


@pytest.fixture
def queue_path(tmp_path: Path) -> Path:
    return tmp_path / "queue.md"


@pytest.fixture
def names() -> FileNames:
    return lambda folder: sorted(each.name for each in folder.iterdir())


def failing_replace(source: object, destination: object) -> None:
    raise OSError(28, "No space left on device")


class TestReading:
    def test_a_file_that_is_not_there_is_no_text_rather_than_an_error(
        self, queue_path: Path
    ) -> None:
        assert read_queue_text(queue_path) is None

    def test_the_text_is_read_whole_with_its_line_ends(self, queue_path: Path) -> None:
        written(queue_path, "one\r\ntwo\n")

        assert read_queue_text(queue_path) == "one\r\ntwo\n"

    def test_text_in_another_alphabet_is_read_as_utf_8(self, queue_path: Path) -> None:
        written(queue_path, "Проверить темп\n")

        assert read_queue_text(queue_path) == "Проверить темп\n"

    def test_bytes_that_are_not_utf_8_are_refused_with_the_place(self, queue_path: Path) -> None:
        queue_path.write_bytes(b"ok\n\xff\xfe")

        with pytest.raises(DramaError, match=r"queue file .* is not UTF-8 text: .* at byte 3"):
            read_queue_text(queue_path)

    def test_a_file_past_the_size_cap_is_refused_unread(self, queue_path: Path) -> None:
        queue_path.write_bytes(b"x" * (MAX_QUEUE_BYTES + 1))

        with pytest.raises(DramaError, match=f"queue file is larger than {MAX_QUEUE_BYTES} bytes"):
            read_queue_text(queue_path)

    def test_a_file_just_at_the_cap_is_read(self, queue_path: Path) -> None:
        queue_path.write_bytes(b"x" * MAX_QUEUE_BYTES)

        assert len(read_queue_text(queue_path) or "") == MAX_QUEUE_BYTES

    def test_a_folder_in_its_place_is_refused(self, queue_path: Path) -> None:
        queue_path.mkdir()

        with pytest.raises(FileNotFoundError, match="queue file is not a file"):
            read_queue_text(queue_path)

    def test_a_link_to_nothing_is_not_taken_for_a_file_to_create(
        self, queue_path: Path, tmp_path: Path
    ) -> None:
        queue_path.symlink_to(tmp_path / "gone.md")

        with pytest.raises(FileNotFoundError, match="queue file not found"):
            read_queue_text(queue_path)


class TestWriting:
    def test_a_file_that_was_not_there_is_created(self, queue_path: Path) -> None:
        write_queue_text(queue_path, "first\n", None)

        assert contents(queue_path) == "first\n"

    def test_a_file_that_was_read_is_replaced(self, queue_path: Path) -> None:
        written(queue_path, "old\n")

        write_queue_text(queue_path, "new\n", "old\n")

        assert contents(queue_path) == "new\n"

    def test_line_ends_and_other_alphabets_are_written_as_given(self, queue_path: Path) -> None:
        write_queue_text(queue_path, "Проверить темп\r\n", None)

        assert queue_path.read_bytes() == "Проверить темп\r\n".encode()


class TestWhenSomethingGoesWrong:
    def test_a_file_that_changed_since_it_was_read_is_left_alone(self, queue_path: Path) -> None:
        written(queue_path, "theirs\n")

        with pytest.raises(DramaError, match="changed while it was being updated; nothing"):
            write_queue_text(queue_path, "mine\n", "old\n")

        assert contents(queue_path) == "theirs\n"

    def test_a_file_that_appeared_since_the_command_found_none_is_left_alone(
        self, queue_path: Path
    ) -> None:
        written(queue_path, "theirs\n")

        with pytest.raises(DramaError, match="changed while it was being updated"):
            write_queue_text(queue_path, "mine\n", None)

        assert contents(queue_path) == "theirs\n"

    def test_a_file_that_vanished_since_it_was_read_is_not_created_again(
        self, queue_path: Path
    ) -> None:
        with pytest.raises(DramaError, match="changed while it was being updated"):
            write_queue_text(queue_path, "mine\n", "old\n")

        assert not queue_path.exists()

    def test_a_folder_that_is_not_there_is_refused_by_name(self, tmp_path: Path) -> None:
        missing = tmp_path / "docs" / "queue.md"

        with pytest.raises(DramaError, match="the folder of the queue file does not exist"):
            write_queue_text(missing, "mine\n", None)

    def test_a_failed_replace_leaves_the_old_file_and_no_temporary_one(
        self,
        queue_path: Path,
        tmp_path: Path,
        names: FileNames,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        written(queue_path, "old\n")
        monkeypatch.setattr("dramakit.atomic_write.os.replace", failing_replace)

        with pytest.raises(DramaError, match="No space left on device"):
            write_queue_text(queue_path, "new\n", "old\n")

        assert (contents(queue_path), names(tmp_path)) == ("old\n", ["queue.md"])
