"""A package file read with its layout and written back with a few members set."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dramakit.errors import DramaError, PackageError
from dramakit.package_edit import (
    Layout,
    object_member,
    read_package_file,
    with_members,
    write_package_file,
)

DOCUMENT = {
    "package_id": "night-bakery",
    "script": {"file": "s.fountain", "beats": [1, 2]},
    "n": 1.5,
}


def stored(folder: Path, text: str, name: str = "package.json") -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8", newline="")
    return path


@pytest.fixture
def package_path(tmp_path: Path) -> Path:
    return stored(tmp_path, json.dumps(DOCUMENT, indent=2) + "\n")


def folder_files(folder: Path) -> list[str]:
    return sorted(each.name for each in folder.iterdir())


class TestReading:
    @pytest.mark.parametrize("indent", [2, 4, "\t", None])
    @pytest.mark.parametrize("final_newline", [True, False])
    def test_the_indent_and_the_last_line_break_of_a_file_are_found(
        self, tmp_path: Path, indent: int | str | None, final_newline: bool
    ) -> None:
        text = json.dumps(DOCUMENT, indent=indent) + ("\n" if final_newline else "")

        read = read_package_file(stored(tmp_path, text))

        assert read.layout is not None
        assert (read.layout.indent, read.layout.final_newline) == (indent, final_newline)
        assert read.layout.render(read.document) == text

    def test_words_written_out_as_they_are_are_a_layout_of_their_own(self, tmp_path: Path) -> None:
        document = {"idea": "Привет, мир"}
        escaped = stored(tmp_path, json.dumps(document, indent=2), "a.json")
        plain = stored(tmp_path, json.dumps(document, indent=2, ensure_ascii=False), "b.json")

        assert read_package_file(escaped).layout == Layout(2, True, False)
        assert read_package_file(plain).layout == Layout(2, False, False)

    def test_a_file_that_json_would_write_otherwise_has_no_layout(self, tmp_path: Path) -> None:
        inline = '{\n  "beats": [1, 2],\n  "n": 1\n}\n'

        read = read_package_file(stored(tmp_path, inline))

        assert read.layout is None
        assert read.document == {"beats": [1, 2], "n": 1}

    def test_a_file_with_windows_line_ends_has_no_layout(self, tmp_path: Path) -> None:
        text = json.dumps(DOCUMENT, indent=2).replace("\n", "\r\n")

        assert read_package_file(stored(tmp_path, text)).layout is None

    def test_the_text_is_kept_as_it_was_read(self, package_path: Path) -> None:
        assert read_package_file(package_path).text == package_path.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("[1, 2]", "holds a JSON list, not an object"),
            ('"night-bakery"', "holds a JSON str, not an object"),
            ("{", "is not valid JSON"),
            ('{"a": 1, "a": 2}', "appears twice"),
            ('{"a": NaN}', "not a finite JSON number"),
            ("", "is not valid JSON"),
        ],
    )
    def test_a_file_that_is_no_package_object_is_refused_with_the_file(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        path = stored(tmp_path, text)

        with pytest.raises(PackageError, match=message) as refused:
            read_package_file(path)

        assert str(path) in str(refused.value)

    def test_bytes_that_are_not_utf_8_are_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "package.json"
        path.write_bytes(b'{"a": "\xff"}')

        with pytest.raises(PackageError, match="not UTF-8 text"):
            read_package_file(path)

    def test_a_file_that_is_not_there_is_refused_as_a_package_error(self, tmp_path: Path) -> None:
        with pytest.raises(PackageError, match="package file not found"):
            read_package_file(tmp_path / "gone.json")


class TestWriting:
    def test_the_document_is_written_in_the_layout_the_file_had(self, tmp_path: Path) -> None:
        path = stored(tmp_path, json.dumps(DOCUMENT, indent=4))
        read = read_package_file(path)

        kept = write_package_file(read, {**read.document, "n": 2})

        assert kept is True
        assert path.read_text(encoding="utf-8") == json.dumps({**DOCUMENT, "n": 2}, indent=4)

    def test_a_file_in_no_layout_is_written_in_the_usual_one_and_says_so(
        self, tmp_path: Path
    ) -> None:
        path = stored(tmp_path, '{\n  "beats": [1, 2]\n}\n')
        read = read_package_file(path)

        kept = write_package_file(read, {"beats": [1, 2], "n": 2})

        assert kept is False
        assert (
            path.read_text(encoding="utf-8")
            == '{\n  "beats": [\n    1,\n    2\n  ],\n  "n": 2\n}\n'
        )

    def test_a_file_that_changed_since_it_was_read_is_left_alone(self, package_path: Path) -> None:
        read = read_package_file(package_path)
        package_path.write_text('{"someone": "else"}\n', encoding="utf-8")

        with pytest.raises(DramaError, match="changed while it was being updated"):
            write_package_file(read, {**read.document, "n": 2})

        assert package_path.read_text(encoding="utf-8") == '{"someone": "else"}\n'

    def test_no_other_file_is_left_beside_the_package(self, package_path: Path) -> None:
        read = read_package_file(package_path)

        write_package_file(read, {**read.document, "n": 2})

        assert folder_files(package_path.parent) == ["package.json"]

    def test_a_link_to_the_package_file_stays_a_link(self, tmp_path: Path) -> None:
        real = stored(tmp_path, json.dumps(DOCUMENT, indent=2) + "\n", "real.json")
        link = tmp_path / "package.json"
        link.symlink_to(real)
        read = read_package_file(link)

        write_package_file(read, {**read.document, "n": 2})

        assert link.is_symlink()
        assert json.loads(real.read_text(encoding="utf-8"))["n"] == 2

    def test_the_mode_of_the_file_is_kept(self, package_path: Path) -> None:
        package_path.chmod(0o640)
        read = read_package_file(package_path)

        write_package_file(read, {**read.document, "n": 2})

        assert package_path.stat().st_mode & 0o777 == 0o640

    def test_a_package_file_read_again_after_the_write_has_the_same_layout(
        self, package_path: Path
    ) -> None:
        read = read_package_file(package_path)
        write_package_file(read, {**read.document, "n": 2})

        again = read_package_file(package_path)

        assert again.layout == read.layout


SCRIPT_MEMBERS = {"format": "fountain", "file": "s.fountain", "beats": [1], "words": 5}


class TestSettingMembers:
    def test_a_member_the_object_has_keeps_its_place(self) -> None:
        result = with_members(SCRIPT_MEMBERS, {"file": "t.fountain"})

        assert list(result.items()) == [
            ("format", "fountain"),
            ("file", "t.fountain"),
            ("beats", [1]),
            ("words", 5),
        ]

    def test_a_new_member_goes_behind_the_one_named(self) -> None:
        result = with_members(SCRIPT_MEMBERS, {"sha256": "ab"}, after="file")

        assert list(result) == ["format", "file", "sha256", "beats", "words"]

    def test_new_members_keep_the_order_they_are_given_in(self) -> None:
        result = with_members(SCRIPT_MEMBERS, {"x": 1, "y": 2}, after="format")

        assert list(result) == ["format", "x", "y", "file", "beats", "words"]

    def test_a_new_member_goes_last_when_nothing_is_named_or_the_name_is_not_there(self) -> None:
        assert list(with_members(SCRIPT_MEMBERS, {"x": 1})) == [*SCRIPT_MEMBERS, "x"]
        assert list(with_members(SCRIPT_MEMBERS, {"x": 1}, after="gone")) == [*SCRIPT_MEMBERS, "x"]

    def test_the_object_given_is_not_changed(self) -> None:
        owner = {"a": 1}

        with_members(owner, {"a": 2, "b": 3}, after="a")

        assert owner == {"a": 1}

    def test_a_member_that_is_set_to_nothing_is_still_set(self) -> None:
        assert with_members({"a": 1}, {"a": None}) == {"a": None}


class TestObjectMember:
    def test_an_object_is_given_back(self) -> None:
        assert object_member({"script": {"file": "s"}}, "script") == {"file": "s"}

    @pytest.mark.parametrize("held", [None, [], "s", 3])
    def test_anything_else_is_refused_by_name(self, held: object) -> None:
        with pytest.raises(PackageError, match="script of the package file is not a JSON object"):
            object_member({"script": held}, "script")

    def test_a_missing_member_is_refused_by_name(self) -> None:
        with pytest.raises(PackageError, match="script of the package file"):
            object_member({}, "script")
