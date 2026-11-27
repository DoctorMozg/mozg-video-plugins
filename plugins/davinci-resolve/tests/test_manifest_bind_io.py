"""dvr-manifest bind, file side: JSON inputs, hashes, ids and the pinned contract version."""

from __future__ import annotations

import hashlib
import inspect
import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from dvrkit.manifest import SCHEMA_PATH
from dvrkit.manifest_bind_io import (
    ID_RULE,
    BindInputError,
    CachedHasher,
    StreamingHasher,
    is_valid_id,
    natural_key,
    pinned_version,
    present,
    read_json_object,
    safe_resolve,
)
from dvrkit.manifest_cli import MAX_MANIFEST_BYTES
from manifest_docs import bundled_version

needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads files whatever their mode"
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


@pytest.fixture
def locked_folder(folder: Path) -> Iterator[Path]:
    """A folder with a file in it that nobody may enter; the mode is given back afterwards."""
    locked = folder / "locked"
    locked.mkdir()
    (locked / "a.mp4").write_bytes(b"x")
    locked.chmod(0)
    yield locked
    locked.chmod(0o755)


class TestIds:
    def test_the_rule_is_the_one_the_schema_states(self) -> None:
        assert ID_RULE == (
            "letters, digits, '_', '.' and '-', starting with a letter or digit, "
            "up to 128 characters"
        )

    @pytest.mark.parametrize(
        "value",
        ["s1", "S1", "0", "shot_1", "shot-1", "shot.1", "a" * 128, "1a", "s1_a2", "x.y-z_w"],
    )
    def test_a_text_the_schema_accepts_is_a_valid_id(self, value: str) -> None:
        assert is_valid_id(value)

    @pytest.mark.parametrize(
        "value",
        [
            "",
            ".s1",
            "_s1",
            "-s1",
            "s 1",
            "s1\n",
            "s/1",
            "сцена",
            "sé",
            "a" * 129,
            "s1\x00",
            None,
            7,
            ["s1"],
        ],
        ids=lambda value: repr(value)[:20],
    )
    def test_anything_else_is_not(self, value: object) -> None:
        assert not is_valid_id(value)


class TestNaturalOrder:
    def test_numbers_inside_names_count_as_numbers(self) -> None:
        names = ["s100", "s10", "s2", "s1", "s20", "s3"]

        assert sorted(names, key=natural_key) == ["s1", "s2", "s3", "s10", "s20", "s100"]

    def test_every_number_of_a_name_counts(self) -> None:
        names = ["a10b2", "a2b10", "a2b9", "a10b10"]

        assert sorted(names, key=natural_key) == ["a2b9", "a2b10", "a10b2", "a10b10"]

    def test_leading_zeros_do_not_change_the_value(self) -> None:
        assert natural_key("s002") == natural_key("s2")
        assert natural_key("s0") == natural_key("s00")

    def test_a_longer_run_of_digits_is_a_bigger_number(self) -> None:
        assert natural_key("s9") < natural_key("s10") < natural_key("s011")

    def test_digits_of_another_script_are_text(self) -> None:
        assert natural_key("s٣") == ((1, 0, "s٣"),)

    def test_a_number_comes_before_a_word_at_the_same_place(self) -> None:
        assert natural_key("10") < natural_key("a")
        assert natural_key("1a") < natural_key("aa")

    def test_a_huge_number_is_compared_without_being_converted(self) -> None:
        huge = "s" + "9" * 5000

        assert natural_key("s1") < natural_key(huge)

    def test_an_empty_name_has_an_empty_key(self) -> None:
        assert natural_key("") == ()


class TestPaths:
    def test_a_link_loop_falls_back_to_the_lexical_path(self, folder: Path) -> None:
        loop = folder / "loop.mp4"
        loop.symlink_to(loop)

        assert safe_resolve(loop) == loop

    def test_a_link_to_nothing_resolves_to_its_target(self, folder: Path) -> None:
        dangling = folder / "link.mp4"
        dangling.symlink_to(folder / "nowhere.mp4")

        assert safe_resolve(dangling) == folder / "nowhere.mp4"

    def test_a_name_with_a_NUL_falls_back_to_the_lexical_path(self, folder: Path) -> None:
        assert safe_resolve(folder / "a\x00b.mp4") == folder / "a\x00b.mp4"

    def test_a_relative_path_becomes_absolute(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(folder)

        assert safe_resolve(Path("a.mp4")) == folder.resolve() / "a.mp4"

    def test_links_are_followed(self, folder: Path) -> None:
        (folder / "real.mp4").write_bytes(b"x")
        (folder / "link.mp4").symlink_to(folder / "real.mp4")

        assert safe_resolve(folder / "link.mp4") == (folder / "real.mp4").resolve()

    def test_a_file_is_present(self, folder: Path) -> None:
        (folder / "a.mp4").write_bytes(b"x")

        assert present(folder / "a.mp4")

    @pytest.mark.parametrize("name", ["gone.mp4", "loop.mp4", "dangling.mp4", "a\x00b.mp4"])
    def test_nothing_is_not_present(self, folder: Path, name: str) -> None:
        (folder / "loop.mp4").symlink_to(folder / "loop.mp4")
        (folder / "dangling.mp4").symlink_to(folder / "nowhere.mp4")

        assert not present(folder / name)

    @needs_permissions
    def test_a_folder_that_cannot_be_entered_hides_its_files(self, locked_folder: Path) -> None:
        assert not present(locked_folder / "a.mp4")


class TestReadJson:
    def test_an_object_is_read(self, folder: Path) -> None:
        path = folder / "m.json"
        path.write_text('{"a": [1, 2.5, "x"]}', encoding="utf-8")

        assert read_json_object(path, "skeleton") == {"a": [1, 2.5, "x"]}

    def test_a_file_that_is_not_there_is_named(self, folder: Path) -> None:
        with pytest.raises(BindInputError) as raised:
            read_json_object(folder / "gone.json", "skeleton")

        assert str(raised.value) == f"skeleton not found: {folder / 'gone.json'}"

    def test_a_link_to_nothing_is_a_file_that_is_not_there(self, folder: Path) -> None:
        (folder / "link.json").symlink_to(folder / "nowhere.json")

        with pytest.raises(BindInputError, match="ledger not found"):
            read_json_object(folder / "link.json", "ledger")

    def test_a_folder_is_not_a_file(self, folder: Path) -> None:
        with pytest.raises(BindInputError) as raised:
            read_json_object(folder, "ledger")

        assert str(raised.value) == f"ledger path is not a file: {folder}"

    @needs_permissions
    def test_a_file_that_cannot_be_read_is_named(self, folder: Path) -> None:
        path = folder / "m.json"
        path.write_text("{}", encoding="utf-8")
        path.chmod(0)

        with pytest.raises(BindInputError) as raised:
            read_json_object(path, "skeleton")

        assert str(raised.value) == f"cannot read the skeleton {path}: Permission denied"

    def test_the_ceiling_is_that_of_the_manifest_checker(self) -> None:
        default = inspect.signature(read_json_object).parameters["limit"].default
        assert default == MAX_MANIFEST_BYTES

    def test_a_file_over_the_limit_is_refused_and_one_at_the_limit_is_read(
        self, folder: Path
    ) -> None:
        path = folder / "m.json"
        path.write_text('{"a": 1}', encoding="utf-8")

        assert read_json_object(path, "skeleton", limit=8) == {"a": 1}
        with pytest.raises(BindInputError) as raised:
            read_json_object(path, "skeleton", limit=7)
        assert str(raised.value) == f"the skeleton is larger than 7 bytes: {path}"

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (b"\xff\xfe{}", "is not UTF-8 text: invalid start byte"),
            (b"", "is not JSON: Expecting value: line 1 column 1 (char 0)"),
            (b"{", "is not JSON: Expecting property name enclosed in double quotes"),
            (b'{"a": 1, "a": 2}', "is not JSON: the key 'a' appears twice in one object"),
            (b'{"a": NaN}', "is not JSON: NaN is not a finite JSON number"),
            (b"[" * 100000, "is not JSON: the text is nested too deeply to read"),
            (b"[1]", "must hold a JSON object, got a list"),
            (b'"text"', "must hold a JSON object, got 'text'"),
            (b"null", "must hold a JSON object, got None"),
        ],
        ids=[
            "not UTF-8",
            "empty",
            "cut short",
            "repeated key",
            "NaN",
            "absurd nesting",
            "an array",
            "a string",
            "null",
        ],
    )
    def test_a_file_that_is_no_json_object_says_why(
        self, folder: Path, data: bytes, message: str
    ) -> None:
        path = folder / "m.json"
        path.write_bytes(data)

        with pytest.raises(BindInputError) as raised:
            read_json_object(path, "ledger")

        assert str(raised.value).startswith(f"the ledger {path} ")
        assert message in str(raised.value)

    def test_a_repeated_key_of_thousands_of_characters_stays_short(self, folder: Path) -> None:
        key = "k" * 5000
        path = folder / "m.json"
        path.write_text(f'{{"{key}": 1, "{key}": 2}}', encoding="utf-8")

        with pytest.raises(BindInputError) as raised:
            read_json_object(path, "ledger")

        assert len(str(raised.value)) < 500


class TestHashing:
    @pytest.mark.parametrize("size", [700_000, 0], ids=["several blocks", "an empty file"])
    def test_the_digest_is_the_sha256_of_the_bytes(self, folder: Path, size: int) -> None:
        data = os.urandom(size)
        path = folder / "a.mp4"
        path.write_bytes(data)

        assert StreamingHasher().digest(path) == hashlib.sha256(data).hexdigest()

    def test_a_file_that_is_not_there_is_an_error(self, folder: Path) -> None:
        with pytest.raises(FileNotFoundError):
            StreamingHasher().digest(folder / "a.mp4")

    def test_a_folder_is_an_error(self, folder: Path) -> None:
        with pytest.raises(IsADirectoryError):
            StreamingHasher().digest(folder)

    def test_a_streaming_hasher_reads_the_file_every_time(self, folder: Path) -> None:
        path = folder / "a.mp4"
        path.write_bytes(b"first")
        hasher = StreamingHasher()
        hasher.digest(path)
        path.write_bytes(b"second")

        assert hasher.digest(path) == hashlib.sha256(b"second").hexdigest()


class CountingHasher:
    def __init__(self) -> None:
        self.paths: list[Path] = []

    def digest(self, path: Path) -> str:
        self.paths.append(path)
        return path.read_bytes().decode()


class TestCachedHasher:
    def test_a_file_asked_for_twice_is_read_once(self, folder: Path) -> None:
        path = folder / "a.mp4"
        path.write_bytes(b"first")
        inner = CountingHasher()
        hasher = CachedHasher(inner)
        first = hasher.digest(path)

        path.write_bytes(b"second")

        assert hasher.digest(path) == first == "first"
        assert inner.paths == [path]

    def test_a_file_that_is_not_there_is_an_error_and_is_not_remembered(self, folder: Path) -> None:
        hasher = CachedHasher(StreamingHasher())
        with pytest.raises(FileNotFoundError):
            hasher.digest(folder / "a.mp4")

        (folder / "a.mp4").write_bytes(b"late")

        assert hasher.digest(folder / "a.mp4") == hashlib.sha256(b"late").hexdigest()

    def test_each_run_starts_with_nothing_remembered(self, folder: Path) -> None:
        path = folder / "a.mp4"
        path.write_bytes(b"first")
        inner = CountingHasher()
        CachedHasher(inner).digest(path)
        path.write_bytes(b"second")

        assert CachedHasher(inner).digest(path) == "second"


class TestPinnedVersion:
    def test_the_manifest_schema_pins_the_version_bind_writes(self) -> None:
        assert pinned_version(SCHEMA_PATH) == bundled_version()

    @pytest.mark.parametrize(
        "schema",
        [
            "[]",
            '{"properties": []}',
            '{"properties": {}}',
            '{"properties": {"contract_version": []}}',
            '{"properties": {"contract_version": {}}}',
            '{"properties": {"contract_version": {"const": ""}}}',
            '{"properties": {"contract_version": {"const": 1}}}',
        ],
    )
    def test_a_version_that_is_not_pinned_as_text_is_an_error(
        self, folder: Path, schema: str
    ) -> None:
        path = folder / "schema.json"
        path.write_text(schema, encoding="utf-8")

        message = f"{path} must pin properties.contract_version with const"

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            pinned_version(path)

    def test_a_schema_that_pins_a_version_gives_it(self, folder: Path) -> None:
        path = folder / "schema.json"
        path.write_text('{"properties": {"contract_version": {"const": "7.1"}}}', encoding="utf-8")

        assert pinned_version(path) == "7.1"
