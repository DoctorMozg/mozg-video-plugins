"""Strict JSON: what the stock parser lets through and this one refuses, and the file reader."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.strict_json import (
    MAX_JSON_BYTES,
    NonFiniteNumberError,
    RepeatedKeyError,
    StrictJsonError,
    loads_strict,
    read_json_file,
)

WriteFile = Callable[[bytes | str], Path]
ACCENT = "\N{LATIN SMALL LETTER E WITH ACUTE}"
CYRILLIC = "\N{CYRILLIC SMALL LETTER DE}\N{CYRILLIC SMALL LETTER A}"
NON_ASCII = ACCENT + CYRILLIC
LARGEST_FLOAT_INT = int(sys.float_info.max)


@pytest.fixture
def json_file(tmp_path: Path) -> WriteFile:
    """Writes the content to a fresh file of the test folder and returns its path."""

    def write(content: bytes | str) -> Path:
        path = tmp_path / "data.json"
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    return write


class TestLoadsStrict:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ('{"a": 1, "b": [true, null, "x"]}', {"a": 1, "b": [True, None, "x"]}),
            ("[]", []),
            ("{}", {}),
            ("3", 3),
            ('"text"', "text"),
            ("1.5", 1.5),
            ("-0.0", -0.0),
            ("1e5", 100000.0),
            ("123456789012345678901234567890", 123456789012345678901234567890),
        ],
        ids=[
            "mixed",
            "empty list",
            "empty object",
            "integer",
            "string",
            "float",
            "negative zero",
            "exponent",
            "big integer",
        ],
    )
    def test_ordinary_json_reads_like_the_stock_parser(self, text: str, expected: object) -> None:
        assert loads_strict(text) == expected

    def test_the_same_key_in_different_objects_is_fine(self) -> None:
        text = '{"outer": {"a": 1}, "list": [{"a": 1}, {"a": 2}], "a": 3}'

        assert loads_strict(text) == {"outer": {"a": 1}, "list": [{"a": 1}, {"a": 2}], "a": 3}

    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ('{"a": 1, "a": 2}', "a"),
            ('{"x": {"b": 1, "b": 1}}', "b"),
            ('[{"c": 1}, {"d": 1, "d": 2}]', "d"),
            ('{"a": 1, "\\u0061": 2}', "a"),
            ('{"": 1, "": 2}', ""),
        ],
        ids=["top level", "nested", "inside a list", "spelled with an escape", "empty key"],
    )
    def test_a_repeated_key_is_refused_and_named(self, text: str, key: str) -> None:
        with pytest.raises(
            RepeatedKeyError, match=re.escape(f"the key {key!r} appears twice")
        ) as caught:
            loads_strict(text)

        assert caught.value.key == key

    @pytest.mark.parametrize(
        "literal", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999", "1E400", "[1, NaN]"]
    )
    def test_a_number_that_is_not_finite_is_refused(self, literal: str) -> None:
        with pytest.raises(NonFiniteNumberError, match="is not a finite JSON number"):
            loads_strict(literal)

    @pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
    def test_the_refused_literal_is_kept_on_the_error(self, literal: str) -> None:
        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(f"[{literal}]")

        assert caught.value.literal == literal

    @pytest.mark.parametrize(
        "literal",
        ["0", "-0", "42", "9" * 308, str(LARGEST_FLOAT_INT), str(-LARGEST_FLOAT_INT)],
        ids=["zero", "minus zero", "small", "308 digits", "largest float", "most negative float"],
    )
    def test_an_integer_a_float_can_hold_is_kept_exactly(self, literal: str) -> None:
        value = loads_strict(literal)

        assert type(value) is int
        assert value == int(literal)

    @pytest.mark.parametrize(
        "literal",
        [str(10**309), str(-(10**309)), "1" + "0" * 399, "7" * 5001, "1" + "0" * 400 + ".5"],
        ids=["past a float", "past a float below", "400 digits", "5001 digits", "long float"],
    )
    @pytest.mark.parametrize(
        "template", ["{}", '{{"take": {{"bytes": [{}]}}}}'], ids=["top level", "nested"]
    )
    def test_a_number_no_float_can_hold_is_refused_in_brief(
        self, literal: str, template: str
    ) -> None:
        with pytest.raises(NonFiniteNumberError, match="is not a finite JSON number") as caught:
            loads_strict(template.format(literal))

        assert len(str(caught.value)) < 80
        assert caught.value.literal == literal

    def test_nesting_beyond_the_stack_is_a_strict_json_error(self) -> None:
        with pytest.raises(StrictJsonError, match="nested too deeply"):
            loads_strict("[" * 200_000)

    @pytest.mark.parametrize("text", ["", " ", "{", '{"a": }', "[1,]", "{'a': 1}", "tru", '"x'])
    def test_broken_json_stays_a_value_error(self, text: str) -> None:
        with pytest.raises(json.JSONDecodeError) as caught:
            loads_strict(text)
        assert caught.value.doc == text
        assert caught.value.msg

    @pytest.mark.parametrize(
        "value", [None, b"{}", 1, ["{}"]], ids=["none", "bytes", "int", "list"]
    )
    def test_only_text_is_parsed(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=re.escape(f"text must be a str, got {type(value).__name__}")
        ):
            loads_strict(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "error",
        [RepeatedKeyError("a"), NonFiniteNumberError("NaN")],
        ids=["repeated", "non-finite"],
    )
    def test_every_refusal_is_a_value_error(self, error: StrictJsonError) -> None:
        assert isinstance(error, ValueError)


class TestReadJsonFile:
    def test_reads_a_document(self, json_file: WriteFile) -> None:
        assert read_json_file(json_file('{"a": [1, 2]}'), "rules") == {"a": [1, 2]}

    def test_reads_non_ascii_text_as_utf8(self, json_file: WriteFile) -> None:
        path = json_file(f'{{"name": "{NON_ASCII}"}}')

        assert read_json_file(path, "rules") == {"name": NON_ASCII}

    def test_a_file_exactly_at_the_limit_is_read(self, json_file: WriteFile) -> None:
        content = '{"a": 1}'

        assert read_json_file(json_file(content), "rules", len(content)) == {"a": 1}

    def test_a_file_one_byte_over_the_limit_is_refused(self, json_file: WriteFile) -> None:
        content = '{"a": 1}'
        path = json_file(content)

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules is larger than {len(content) - 1} bytes: {path}"),
        ):
            read_json_file(path, "rules", len(content) - 1)

    def test_the_default_limit_is_thirty_two_mebibytes(self) -> None:
        assert MAX_JSON_BYTES == 32 * 1024 * 1024

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        path = tmp_path / "absent.json"

        with pytest.raises(FileNotFoundError, match=re.escape(f"rules not found: {path}")):
            read_json_file(path, "rules")

    def test_a_dangling_symlink_counts_as_missing(self, tmp_path: Path) -> None:
        link = tmp_path / "link.json"
        link.symlink_to(tmp_path / "nowhere.json")

        with pytest.raises(FileNotFoundError, match="rules not found"):
            read_json_file(link, "rules")

    def test_a_folder_is_not_a_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match=re.escape(f"rules is not a file: {tmp_path}")):
            read_json_file(tmp_path, "rules")

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads files whatever their mode")
    def test_an_unreadable_file_says_why(self, json_file: WriteFile) -> None:
        path = json_file("{}")
        path.chmod(0)

        with pytest.raises(
            OSError, match=re.escape(f"cannot read rules {path}: Permission denied")
        ):
            read_json_file(path, "rules")

    def test_text_that_is_not_utf8_is_refused_with_the_place(self, json_file: WriteFile) -> None:
        path = json_file(b'{"a": "\xff"}')

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path} is not UTF-8 text: invalid start byte at byte 7"),
        ):
            read_json_file(path, "rules")

    def test_a_byte_order_mark_is_refused(self, json_file: WriteFile) -> None:
        path = json_file(b"\xef\xbb\xbf{}")

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path} is not valid JSON: Unexpected UTF-8 BOM"),
        ):
            read_json_file(path, "rules")

    def test_broken_json_names_file_and_position(self, json_file: WriteFile) -> None:
        path = json_file('{"a": 1,}')

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path} is not valid JSON: ") + r".*line 1 column",
        ):
            read_json_file(path, "rules")

    def test_an_empty_file_is_not_valid_json(self, json_file: WriteFile) -> None:
        path = json_file(b"")

        with pytest.raises(StrictJsonError, match="is not valid JSON"):
            read_json_file(path, "rules")

    def test_a_repeated_key_names_file_and_key(self, json_file: WriteFile) -> None:
        path = json_file('{"a": 1, "a": 2}')

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path}: the key 'a' appears twice in one object"),
        ):
            read_json_file(path, "rules")

    def test_nan_in_a_file_names_the_file(self, json_file: WriteFile) -> None:
        path = json_file('{"a": NaN}')

        with pytest.raises(
            StrictJsonError, match=re.escape(f"rules {path}: NaN is not a finite JSON number")
        ):
            read_json_file(path, "rules")

    def test_an_integer_no_float_can_hold_names_the_file(self, json_file: WriteFile) -> None:
        path = json_file('{"bytes": 1' + "0" * 399 + "}")
        expected = f"rules {path}: 100000000000... (400 characters) is not a finite JSON number"

        with pytest.raises(StrictJsonError, match=re.escape(expected)):
            read_json_file(path, "rules")

    def test_a_folder_with_spaces_and_unicode_in_its_name_is_fine(self, tmp_path: Path) -> None:
        folder = tmp_path / f"caf{ACCENT} data"
        folder.mkdir()
        path = folder / f"r{ACCENT}gles-{CYRILLIC}.json"
        path.write_text("[1]", encoding="utf-8")

        assert read_json_file(path, "rules") == [1]

    @pytest.mark.parametrize("what", ["", "  ", None])
    def test_what_must_be_a_text(self, json_file: WriteFile, what: object) -> None:
        with pytest.raises(ValueError, match="what must be a non-empty text"):
            read_json_file(json_file("{}"), what)  # type: ignore[arg-type]

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True])
    def test_the_limit_must_be_a_positive_whole_number(
        self, json_file: WriteFile, limit: int
    ) -> None:
        with pytest.raises(ValueError, match="max_bytes must be a whole number, 1 or more"):
            read_json_file(json_file("{}"), "rules", limit)

    def test_a_refused_encoding_is_logged(
        self, json_file: WriteFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = json_file(b"\xff")

        with (
            caplog.at_level(logging.WARNING, logger="dramakit.textfile"),
            pytest.raises(StrictJsonError),
        ):
            read_json_file(path, "rules")

        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert str(path) in caplog.text
