"""The input and output chores the command lines share."""

from __future__ import annotations

import errno
import inspect
import io
import logging
import os
import re
from pathlib import Path

import pytest
from dvrkit import cli_io
from dvrkit.cli_io import (
    MAX_JSON_BYTES,
    PART_SUFFIX,
    PATH_LIMIT,
    FileTooLargeError,
    InputFileError,
    claim,
    escape_unencodable,
    json_text,
    part_path,
    place,
    read_bounded_text,
    read_capped,
    read_capped_text,
    remove_own,
    write_new_text,
)

WHAT = "claims file"
LIMIT = 16
TEXT = "héllo ёж\n"


@pytest.fixture
def world(tmp_path: Path) -> Path:
    """A folder with one file of each kind the reader must tell apart."""
    (tmp_path / "text.txt").write_text(TEXT, encoding="utf-8")
    (tmp_path / "empty.txt").write_bytes(b"")
    (tmp_path / "exact.txt").write_bytes(b"x" * LIMIT)
    (tmp_path / "over.txt").write_bytes(b"x" * (LIMIT + 1))
    (tmp_path / "latin.txt").write_bytes(b"caf\xff")
    (tmp_path / "folder").mkdir()
    os.mkfifo(tmp_path / "pipe")
    return tmp_path


@pytest.fixture
def no_hard_links(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file system that refuses hard links, as FAT and some network shares do."""

    def refuse(source: Path, target: Path) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", refuse)


class TestReadBoundedText:
    @pytest.mark.parametrize(
        ("name", "text"), [("text.txt", TEXT), ("empty.txt", ""), ("exact.txt", "x" * LIMIT)]
    )
    def test_a_file_within_the_limit_comes_back_whole(
        self, world: Path, name: str, text: str
    ) -> None:
        assert read_bounded_text(world / name, WHAT, LIMIT) == text

    @pytest.mark.parametrize(
        ("name", "message"),
        [
            ("gone.txt", r"^claims file not found: '.*gone\.txt'$"),
            ("over.txt", r"^claims file '.*over\.txt' is larger than 16 bytes$"),
            ("latin.txt", r"^claims file '.*latin\.txt' is not UTF-8 text \(invalid start byte\)$"),
            ("folder", r"^claims file '.*folder' is not a regular file$"),
            ("pipe", r"^claims file '.*pipe' is not a regular file$"),
            ("a\0b", r"^claims file '.*' cannot be read \(.*null"),
        ],
    )
    def test_a_file_that_cannot_be_used_is_named_with_the_reason(
        self, world: Path, name: str, message: str
    ) -> None:
        with pytest.raises(InputFileError, match=message):
            read_bounded_text(world / name, WHAT, LIMIT)

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
    def test_a_file_without_read_permission_is_named(self, world: Path) -> None:
        secret = world / "secret.txt"
        secret.write_text("x", encoding="utf-8")
        secret.chmod(0)
        with pytest.raises(InputFileError, match=r"cannot be read \(Permission denied\)"):
            read_bounded_text(secret, WHAT, LIMIT)

    def test_a_long_path_is_cut_in_the_message(self, world: Path) -> None:
        with pytest.raises(InputFileError) as raised:
            read_bounded_text(world / ("n" * 400), WHAT, LIMIT)
        assert len(raised.value.args[0]) <= PATH_LIMIT + 60
        assert "…" in raised.value.args[0]

    @pytest.mark.parametrize(
        ("path", "what", "limit", "words"),
        [
            ("text.txt", WHAT, LIMIT, "path must be a Path"),
            (Path("text.txt"), " ", LIMIT, "what must be a non-empty text"),
            (Path("text.txt"), WHAT, 0, "limit must be a positive number, got 0"),
        ],
    )
    def test_the_inputs_are_validated(
        self, path: object, what: str, limit: int, words: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(words)):
            read_bounded_text(path, what, limit)  # type: ignore[arg-type]


class TestReadCapped:
    def test_the_default_limit_is_32_mebibytes(self) -> None:
        assert MAX_JSON_BYTES == 32 * 2**20
        assert inspect.signature(read_capped).parameters["limit"].default == MAX_JSON_BYTES

    @pytest.mark.parametrize(
        ("name", "data"),
        [("text.txt", TEXT.encode()), ("empty.txt", b""), ("exact.txt", b"x" * LIMIT)],
    )
    def test_a_file_within_the_limit_comes_back_as_it_is(
        self, world: Path, name: str, data: bytes
    ) -> None:
        assert read_capped(world / name, LIMIT) == data

    def test_one_byte_over_the_limit_is_refused(self, world: Path) -> None:
        with pytest.raises(FileTooLargeError):
            read_capped(world / "over.txt", LIMIT)

    def test_the_refusal_names_the_file_and_the_limit_like_any_failed_read(
        self, world: Path
    ) -> None:
        with pytest.raises(
            OSError, match=r"^\[Errno 27\] file is larger than 16 bytes: "
        ) as raised:
            read_capped(world / "over.txt", LIMIT)

        assert (raised.value.errno, raised.value.filename) == (errno.EFBIG, str(world / "over.txt"))
        assert isinstance(raised.value, FileTooLargeError)
        assert raised.value.limit == LIMIT

    def test_the_refusal_is_logged_with_the_limit(
        self, world: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.cli_io")

        with pytest.raises(FileTooLargeError):
            read_capped(world / "over.txt", LIMIT)

        assert "over.txt" in caplog.text
        assert "is larger than 16 bytes: refused" in caplog.text

    @pytest.mark.skipif(not Path("/dev/zero").exists(), reason="needs an endless file")
    def test_a_file_that_never_ends_is_refused_and_not_read_to_its_end(self) -> None:
        with pytest.raises(FileTooLargeError):
            read_capped(Path("/dev/zero"), LIMIT)

    def test_a_missing_file_is_the_error_of_the_file_system(self, world: Path) -> None:
        with pytest.raises(FileNotFoundError, match=r"gone\.txt"):
            read_capped(world / "gone.txt", LIMIT)

    def test_a_folder_is_the_error_of_the_file_system(self, world: Path) -> None:
        with pytest.raises(IsADirectoryError):
            read_capped(world / "folder", LIMIT)

    @pytest.mark.parametrize("path", ["text.txt", None, 5], ids=repr)
    def test_a_path_that_is_no_path_is_refused_with_what_it_was(self, path: object) -> None:
        with pytest.raises(ValueError, match=re.escape(f"path must be a Path, got {path!r}")):
            read_capped(path, LIMIT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True, None, "16"], ids=repr)
    def test_a_limit_that_is_no_count_of_bytes_is_refused(self, world: Path, limit: object) -> None:
        with pytest.raises(ValueError, match="limit must be a whole number, 1 or more"):
            read_capped(world / "text.txt", limit)  # type: ignore[arg-type]


class TestReadCappedText:
    @pytest.mark.parametrize(
        ("raw", "text"),
        [
            (TEXT.encode(), TEXT),
            (b"a\r\nb\rc\nd", "a\nb\nc\nd"),
            (b"", ""),
        ],
        ids=["utf-8", "line ends", "empty"],
    )
    def test_the_text_is_decoded_with_its_line_ends_turned_into_newlines(
        self, tmp_path: Path, raw: bytes, text: str
    ) -> None:
        (tmp_path / "t.txt").write_bytes(raw)

        assert read_capped_text(tmp_path / "t.txt", LIMIT * 2) == text

    def test_a_byte_order_mark_stays_unless_the_encoding_drops_it(self, tmp_path: Path) -> None:
        (tmp_path / "t.json").write_bytes(b"\xef\xbb\xbf[1]")

        assert read_capped_text(tmp_path / "t.json", LIMIT) == "\ufeff[1]"
        assert read_capped_text(tmp_path / "t.json", LIMIT, "utf-8-sig") == "[1]"

    def test_bytes_that_are_no_text_in_the_encoding_are_the_decoders_error(
        self, world: Path
    ) -> None:
        with pytest.raises(UnicodeDecodeError):
            read_capped_text(world / "latin.txt", LIMIT)

    def test_a_file_over_the_limit_is_refused(self, world: Path) -> None:
        with pytest.raises(FileTooLargeError):
            read_capped_text(world / "over.txt", LIMIT)

    def test_the_default_limit_is_the_json_limit(self) -> None:
        assert inspect.signature(read_capped_text).parameters["limit"].default == MAX_JSON_BYTES


class TestJsonText:
    def test_it_is_indented_by_two_and_ends_with_one_newline(self) -> None:
        assert json_text({"a": [1, 2]}) == '{\n  "a": [\n    1,\n    2\n  ]\n}\n'

    def test_keys_keep_the_order_they_were_given_in(self) -> None:
        text = json_text({"b": 1, "a": 2})

        assert text.index('"b"') < text.index('"a"')

    def test_letters_are_kept_and_not_escaped(self) -> None:
        assert json_text({"name": "ünï — кадр"}) == '{\n  "name": "ünï — кадр"\n}\n'

    @pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
    def test_a_number_json_cannot_hold_is_refused(self, number: float) -> None:
        with pytest.raises(ValueError, match="not JSON compliant"):
            json_text({"x": number})

    def test_a_lone_surrogate_is_escaped_so_that_the_text_can_be_written(self) -> None:
        text = json_text({"name": "\ud800", "other": "é"})

        assert text == '{\n  "name": "\\ud800",\n  "other": "\\u00e9"\n}\n'
        assert text.encode("utf-8")

    def test_a_number_json_cannot_hold_is_refused_next_to_a_lone_surrogate_too(self) -> None:
        with pytest.raises(ValueError, match="not JSON compliant"):
            json_text({"name": "\ud800", "x": float("nan")})

    def test_what_json_cannot_hold_at_all_is_the_error_of_the_encoder(self) -> None:
        with pytest.raises(TypeError, match="not JSON serializable"):
            json_text({"x": object()})


class TestPartPath:
    def test_the_name_is_the_target_name_plus_part_in_the_same_folder(self) -> None:
        assert part_path(Path("/a/b c/clip.mp4")) == Path("/a/b c/clip.mp4.part")

    def test_a_name_without_an_extension_gets_the_suffix_too(self) -> None:
        assert part_path(Path("/a/index")) == Path("/a/index.part")

    def test_the_suffix_is_part(self) -> None:
        assert PART_SUFFIX == ".part"

    @pytest.mark.parametrize("target", ["clip.mp4", None], ids=repr)
    def test_a_target_that_is_no_path_is_refused(self, target: object) -> None:
        with pytest.raises(ValueError, match="target must be a Path"):
            part_path(target)  # type: ignore[arg-type]


class TestClaim:
    def test_it_makes_an_empty_file(self, tmp_path: Path) -> None:
        claim(tmp_path / "a.mov.part")

        assert (tmp_path / "a.mov.part").read_bytes() == b""

    def test_a_file_that_is_there_is_refused_and_left_as_it_is(self, tmp_path: Path) -> None:
        path = tmp_path / "a.mov.part"
        path.write_bytes(b"theirs")

        with pytest.raises(FileExistsError):
            claim(path)

        assert path.read_bytes() == b"theirs"

    def test_a_link_to_nothing_is_refused_and_not_followed(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").symlink_to(tmp_path / "elsewhere")

        with pytest.raises(FileExistsError):
            claim(tmp_path / "a.mov.part")

        assert not (tmp_path / "elsewhere").exists()

    def test_a_folder_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").mkdir()

        with pytest.raises(FileExistsError):
            claim(tmp_path / "a.mov.part")

    def test_a_missing_folder_is_the_error_of_the_file_system(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            claim(tmp_path / "missing" / "a.mov.part")

    def test_a_path_that_is_no_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            claim("a.mov.part")  # type: ignore[arg-type]


class TestPlace:
    def test_the_part_gets_its_final_name_and_the_old_name_goes(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")

        place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").read_bytes() == b"made"
        assert not (tmp_path / "a.mov.part").exists()

    def test_a_file_at_the_target_is_never_replaced_and_is_no_case_for_the_fallback(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.cli_io")
        (tmp_path / "a.mov.part").write_bytes(b"made")
        (tmp_path / "a.mov").write_bytes(b"theirs")

        with pytest.raises(FileExistsError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").read_bytes() == b"theirs"
        assert (tmp_path / "a.mov.part").read_bytes() == b"made"
        assert "no hard links" not in caplog.text

    def test_a_link_to_nothing_at_the_target_is_never_replaced_either(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")
        (tmp_path / "a.mov").symlink_to(tmp_path / "elsewhere")

        with pytest.raises(FileExistsError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").is_symlink()
        assert not (tmp_path / "elsewhere").exists()

    def test_a_link_to_a_file_at_the_target_leaves_that_file_alone(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")
        (tmp_path / "theirs").write_bytes(b"theirs")
        (tmp_path / "a.mov").symlink_to(tmp_path / "theirs")

        with pytest.raises(FileExistsError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "theirs").read_bytes() == b"theirs"

    def test_a_part_that_is_gone_is_the_error_of_the_file_system(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert not (tmp_path / "a.mov").exists()

    @pytest.mark.parametrize("code", [errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.ENOSYS])
    def test_where_hard_links_are_not_allowed_the_part_is_renamed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
    ) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")

        def no_links(source: Path, target: Path) -> None:
            raise OSError(code, os.strerror(code))

        monkeypatch.setattr(os, "link", no_links)

        place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").read_bytes() == b"made"
        assert not (tmp_path / "a.mov.part").exists()

    @pytest.mark.usefixtures("no_hard_links")
    def test_the_rename_does_not_replace_a_file_that_is_there_either(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")
        (tmp_path / "a.mov").write_bytes(b"theirs")

        with pytest.raises(FileExistsError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").read_bytes() == b"theirs"
        assert (tmp_path / "a.mov.part").read_bytes() == b"made"

    @pytest.mark.usefixtures("no_hard_links")
    def test_the_rename_does_not_replace_a_link_to_nothing_either(self, tmp_path: Path) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")
        (tmp_path / "a.mov").symlink_to(tmp_path / "elsewhere")

        with pytest.raises(FileExistsError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov").is_symlink()

    def test_any_other_failure_of_the_link_is_passed_on_and_nothing_is_moved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")

        def denied(source: Path, target: Path) -> None:
            raise PermissionError(errno.EACCES, "Permission denied")

        monkeypatch.setattr(os, "link", denied)

        with pytest.raises(PermissionError):
            place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert (tmp_path / "a.mov.part").read_bytes() == b"made"
        assert not (tmp_path / "a.mov").exists()

    @pytest.mark.usefixtures("no_hard_links")
    def test_the_fallback_is_logged(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        (tmp_path / "a.mov.part").write_bytes(b"made")
        caplog.set_level(logging.INFO, logger="dvrkit.cli_io")

        place(tmp_path / "a.mov.part", tmp_path / "a.mov")

        assert "no hard links where 'a.mov' is: moving by rename" in caplog.text

    @pytest.mark.parametrize(
        ("part", "target", "name"),
        [("a.part", Path("a"), "part"), (Path("a.part"), "a", "target")],
        ids=["part", "target"],
    )
    def test_a_name_that_is_no_path_is_refused_by_its_role(
        self, part: object, target: object, name: str
    ) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a Path"):
            place(part, target)  # type: ignore[arg-type]


class TestRemoveOwn:
    def test_it_deletes_the_file(self, tmp_path: Path) -> None:
        (tmp_path / "a.part").write_bytes(b"x")

        remove_own(tmp_path / "a.part")

        assert not (tmp_path / "a.part").exists()

    def test_a_file_that_is_gone_is_no_error(self, tmp_path: Path) -> None:
        remove_own(tmp_path / "a.part")

    def test_a_link_is_removed_and_not_what_it_points_to(self, tmp_path: Path) -> None:
        (tmp_path / "theirs").write_bytes(b"theirs")
        (tmp_path / "a.part").symlink_to(tmp_path / "theirs")

        remove_own(tmp_path / "a.part")

        assert (tmp_path / "theirs").read_bytes() == b"theirs"

    def test_a_folder_is_never_removed(self, tmp_path: Path) -> None:
        (tmp_path / "a.part").mkdir()

        with pytest.raises(OSError, match=r"directory|Operation not permitted"):
            remove_own(tmp_path / "a.part")

        assert (tmp_path / "a.part").is_dir()

    def test_a_path_that_is_no_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            remove_own("a.part")  # type: ignore[arg-type]


class TestWriteNewText:
    def test_it_writes_the_text_in_utf8_under_its_name(self, tmp_path: Path) -> None:
        write_new_text(tmp_path / "r.json", '{"имя": "é"}\n')

        assert (tmp_path / "r.json").read_bytes() == '{"имя": "é"}\n'.encode()

    def test_the_encoding_is_asked_for_and_is_not_left_to_the_locale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[str | None] = []
        real = Path.write_text

        def spy(path: Path, data: str, encoding: str | None = None) -> int:
            asked.append(encoding)
            return real(path, data, encoding=encoding)

        monkeypatch.setattr(Path, "write_text", spy)

        write_new_text(tmp_path / "r.json", "é")

        assert asked == ["utf-8"]

    def test_it_leaves_no_part_behind(self, tmp_path: Path) -> None:
        write_new_text(tmp_path / "r.json", "x")

        assert sorted(entry.name for entry in tmp_path.iterdir()) == ["r.json"]

    def test_a_file_that_is_there_is_not_replaced_and_no_part_is_left(self, tmp_path: Path) -> None:
        (tmp_path / "r.json").write_text("theirs")

        with pytest.raises(FileExistsError):
            write_new_text(tmp_path / "r.json", "mine")

        assert (tmp_path / "r.json").read_text() == "theirs"
        assert sorted(entry.name for entry in tmp_path.iterdir()) == ["r.json"]

    def test_a_part_of_an_earlier_run_is_neither_used_nor_deleted(self, tmp_path: Path) -> None:
        (tmp_path / "r.json.part").write_text("theirs")

        with pytest.raises(FileExistsError):
            write_new_text(tmp_path / "r.json", "mine")

        assert (tmp_path / "r.json.part").read_text() == "theirs"
        assert not (tmp_path / "r.json").exists()

    def test_a_failure_while_writing_removes_the_part_it_made(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def full_disk(path: Path, text: str, encoding: str | None = None) -> int:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(Path, "write_text", full_disk)

        with pytest.raises(OSError, match="No space left"):
            write_new_text(tmp_path / "r.json", "mine")

        assert list(tmp_path.iterdir()) == []

    def test_an_interrupt_removes_the_part_it_made_too(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def interrupted(part: Path, target: Path) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(cli_io, "place", interrupted)

        with pytest.raises(KeyboardInterrupt):
            write_new_text(tmp_path / "r.json", "mine")

        assert list(tmp_path.iterdir()) == []

    def test_a_path_that_is_no_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match="path must be a Path"):
            write_new_text("r.json", "x")  # type: ignore[arg-type]

    @pytest.mark.parametrize("text", [b"x", None, 5], ids=repr)
    def test_a_text_that_is_no_str_is_refused_before_a_file_is_made(
        self, tmp_path: Path, text: object
    ) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            write_new_text(tmp_path / "r.json", text)  # type: ignore[arg-type]

        assert list(tmp_path.iterdir()) == []


class TestEscapeUnencodable:
    def test_a_character_the_stream_cannot_encode_is_written_as_an_escape(self) -> None:
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii", write_through=True)
        escape_unencodable(stream)
        stream.write("café")
        assert raw.getvalue() == b"caf\\xe9"

    def test_a_stream_that_is_no_text_wrapper_is_left_alone(self) -> None:
        stream = io.StringIO()
        escape_unencodable(stream)
        stream.write("café")
        assert stream.getvalue() == "café"
