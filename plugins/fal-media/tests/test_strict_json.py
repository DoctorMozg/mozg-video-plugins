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
from falkit.strict_json import (
    MAX_JSON_BYTES,
    NonFiniteNumberError,
    RepeatedKeyError,
    StrictJsonError,
    loads_strict,
    read_json_file,
)

WriteFile = Callable[[str, bytes | str], Path]
ACCENT = "\N{LATIN SMALL LETTER E WITH ACUTE}"
CYRILLIC = "\N{CYRILLIC SMALL LETTER DE}\N{CYRILLIC SMALL LETTER A}"
DEEP = 100_000
LARGEST = int(sys.float_info.max)
DIGITS_400 = "1" + "0" * 399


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
            ("1e-999", 0.0),
            ("123456789012345678901234567890", 123456789012345678901234567890),
            (
                '{"NaN": "Infinity", "-Infinity": ["NaN"]}',
                {"NaN": "Infinity", "-Infinity": ["NaN"]},
            ),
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
            "underflow to zero",
            "big integer",
            "non-finite words as text",
        ],
    )
    def test_ordinary_json_reads_like_the_stock_parser(self, text: str, expected: object) -> None:
        assert loads_strict(text) == expected

    def test_the_same_key_in_different_objects_is_fine(self) -> None:
        text = '{"outer": {"a": 1}, "list": [{"a": 1}, {"a": 2}], "a": 3}'

        assert loads_strict(text) == {"outer": {"a": 1}, "list": [{"a": 1}, {"a": 2}], "a": 3}

    def test_the_order_of_keys_is_kept(self) -> None:
        loaded = loads_strict('{"b": 1, "a": 2, "c": 3}')

        assert isinstance(loaded, dict)
        assert list(loaded) == ["b", "a", "c"]

    def test_floats_come_back_as_floats_and_integers_as_integers(self) -> None:
        loaded = loads_strict("[1, 1.0, 1e0]")

        assert isinstance(loaded, list)
        assert [type(item) for item in loaded] == [int, float, float]

    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ('{"a": 1, "a": 2}', "a"),
            ('{"a": 1, "b": 2, "a": 3}', "a"),
            ('{"x": {"b": 1, "b": 1}}', "b"),
            ('[{"c": 1}, {"d": 1, "d": 2}]', "d"),
            ('{"a": 1, "\\u0061": 2}', "a"),
            ('{"": 1, "": 2}', ""),
        ],
        ids=[
            "adjacent",
            "apart",
            "nested",
            "inside a list",
            "spelled with an escape",
            "empty key",
        ],
    )
    def test_a_repeated_key_is_refused_and_named(self, text: str, key: str) -> None:
        with pytest.raises(RepeatedKeyError) as caught:
            loads_strict(text)

        assert caught.value.key == key
        assert str(caught.value) == f"the key {key!r} appears twice in one object"

    @pytest.mark.parametrize(
        ("text", "literal"),
        [
            ("NaN", "NaN"),
            ("Infinity", "Infinity"),
            ("-Infinity", "-Infinity"),
            ('{"a": NaN}', "NaN"),
            ("[1, [2, [-Infinity]]]", "-Infinity"),
            ("1e999", "1e999"),
            ("-1e999", "-1e999"),
            ("[1E400]", "1E400"),
        ],
    )
    def test_a_number_that_is_not_finite_is_refused_and_named(
        self, text: str, literal: str
    ) -> None:
        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(text)

        assert caught.value.literal == literal
        assert str(caught.value) == f"{literal} is not a finite JSON number"

    @pytest.mark.parametrize(
        ("literal", "expected"),
        [
            ("0", 0),
            ("-0", 0),
            ("42", 42),
            ("1" + "0" * 307, 10**307),
            (str(LARGEST), LARGEST),
            (str(-LARGEST), -LARGEST),
        ],
        ids=["zero", "negative zero", "small", "308 digits", "largest float", "its negative"],
    )
    def test_an_integer_a_float_can_hold_is_kept_exactly(self, literal: str, expected: int) -> None:
        loaded = loads_strict(literal)

        assert loaded == expected
        assert type(loaded) is int

    @pytest.mark.parametrize("wrap", ["{}", '{{"seed": [{}]}}'], ids=["alone", "nested"])
    @pytest.mark.parametrize(
        "literal",
        [str(10**309), str(-(10**309)), "9" * 309, DIGITS_400, "1" + "0" * 5000],
        ids=["310 digits", "its negative", "309 digits", "400 digits", "5001 digits"],
    )
    def test_an_integer_a_float_cannot_hold_is_refused_and_named_briefly(
        self, literal: str, wrap: str
    ) -> None:
        # Past 4300 digits int() raises a plain ValueError, which must not escape.
        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(wrap.format(literal))

        assert caught.value.literal == literal
        assert str(caught.value).startswith(literal[:12])
        assert len(str(caught.value)) < 80

    def test_a_float_literal_of_hundreds_of_digits_is_named_briefly(self) -> None:
        literal = DIGITS_400 + "0.5"

        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(literal)

        assert caught.value.literal == literal
        assert len(str(caught.value)) < 80

    @pytest.mark.parametrize(
        ("literal", "shown"),
        [("1e" + "9" * 38, "1e" + "9" * 38), ("1e" + "9" * 39, "1e9999999999... (41 characters)")],
        ids=["40 characters", "41 characters"],
    )
    def test_a_literal_longer_than_forty_characters_is_shown_by_its_start(
        self, literal: str, shown: str
    ) -> None:
        with pytest.raises(NonFiniteNumberError, match=f"^{re.escape(shown)} is not a finite"):
            loads_strict(literal)

    @pytest.mark.parametrize("error", [RepeatedKeyError("a"), NonFiniteNumberError("NaN")])
    def test_every_refusal_is_a_strict_json_error_and_a_value_error(
        self, error: StrictJsonError
    ) -> None:
        assert isinstance(error, StrictJsonError)
        assert isinstance(error, ValueError)
        assert not isinstance(error, json.JSONDecodeError)

    @pytest.mark.parametrize("text", ["", " ", "{", '{"a": }', "[1,]", "{'a': 1}", '"x'])
    def test_broken_json_is_the_parsers_own_error(self, text: str) -> None:
        with pytest.raises(json.JSONDecodeError):
            loads_strict(text)

    @pytest.mark.parametrize("text", ["[" * DEEP, '{"a":' * DEEP])
    def test_nesting_too_deep_to_read_is_refused_as_such(self, text: str) -> None:
        with pytest.raises(
            StrictJsonError, match=r"^the text is nested too deeply to read$"
        ) as caught:
            loads_strict(text)

        # A logged traceback would otherwise repeat the parser's recursion frames.
        assert caught.value.__suppress_context__

    @pytest.mark.parametrize("value", [None, 5, b"{}", ["a"], {"a": 1}])
    def test_what_is_not_text_is_refused_by_type(self, value: object) -> None:
        with pytest.raises(ValueError, match=f"^text must be a str, got {type(value).__name__}$"):
            loads_strict(value)  # type: ignore[arg-type]


class TestReadJsonFile:
    def test_reads_a_document(self, make_file: WriteFile) -> None:
        assert read_json_file(make_file("a.json", '{"a": [1, 2]}'), "rules") == {"a": [1, 2]}

    def test_reads_non_ascii_text_as_utf8(self, make_file: WriteFile) -> None:
        path = make_file("a.json", f'{{"name": "{ACCENT}{CYRILLIC}"}}')

        assert read_json_file(path, "rules") == {"name": ACCENT + CYRILLIC}

    def test_a_folder_with_spaces_and_unicode_in_its_name_is_fine(
        self, make_file: WriteFile
    ) -> None:
        path = make_file(f"caf{ACCENT} data/r{ACCENT}gles-{CYRILLIC}.json", "[1]")

        assert read_json_file(path, "rules") == [1]

    def test_a_file_exactly_at_the_limit_is_read(self, make_file: WriteFile) -> None:
        content = '{"a": 1}'

        assert read_json_file(make_file("a.json", content), "rules", len(content)) == {"a": 1}

    def test_a_file_one_byte_over_the_limit_is_refused(self, make_file: WriteFile) -> None:
        content = '{"a": 1}'
        path = make_file("a.json", content)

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
    def test_an_unreadable_file_says_why(self, make_file: WriteFile) -> None:
        path = make_file("a.json", "{}")
        path.chmod(0)

        with pytest.raises(
            OSError, match=re.escape(f"cannot read rules {path}: Permission denied")
        ):
            read_json_file(path, "rules")

    def test_text_that_is_not_utf8_is_refused_with_the_place(self, make_file: WriteFile) -> None:
        path = make_file("a.json", b'{"a": "\xff"}')

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path} is not UTF-8 text: invalid start byte at byte 7"),
        ):
            read_json_file(path, "rules")

    def test_text_that_is_not_utf8_is_logged_as_a_warning(
        self, make_file: WriteFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = make_file("a.json", b"\xff")

        caplog.set_level(logging.WARNING, logger="falkit.strict_json")
        with pytest.raises(StrictJsonError):
            read_json_file(path, "rules")

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (
                logging.WARNING,
                f"rules {path} is not UTF-8 text: "
                "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte",
            )
        ]

    def test_a_byte_order_mark_is_refused(self, make_file: WriteFile) -> None:
        path = make_file("a.json", b"\xef\xbb\xbf{}")

        with pytest.raises(
            StrictJsonError,
            match=re.escape(f"rules {path} is not valid JSON: Unexpected UTF-8 BOM"),
        ):
            read_json_file(path, "rules")

    @pytest.mark.parametrize("content", ['{"a": 1,}', b"", "  "])
    def test_broken_json_names_the_file(self, make_file: WriteFile, content: str | bytes) -> None:
        path = make_file("a.json", content)

        with pytest.raises(StrictJsonError, match=re.escape(f"rules {path} is not valid JSON: ")):
            read_json_file(path, "rules")

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            ('{"a": 1, "a": 2}', "the key 'a' appears twice in one object"),
            ('{"a": NaN}', "NaN is not a finite JSON number"),
            (
                f'{{"a": {DIGITS_400}}}',
                "100000000000... (400 characters) is not a finite JSON number",
            ),
            ("[" * DEEP, "the text is nested too deeply to read"),
        ],
    )
    def test_a_strict_refusal_names_the_file_and_the_reason(
        self, make_file: WriteFile, content: str, reason: str
    ) -> None:
        path = make_file("a.json", content)

        with pytest.raises(StrictJsonError, match=f"^{re.escape(f'rules {path}: {reason}')}$"):
            read_json_file(path, "rules")

    @pytest.mark.parametrize("what", ["", "  ", None])
    def test_what_must_be_a_text(self, make_file: WriteFile, what: object) -> None:
        with pytest.raises(ValueError, match="what must be a non-empty text"):
            read_json_file(make_file("a.json", "{}"), what)  # type: ignore[arg-type]

    @pytest.mark.parametrize("limit", [0, -1, 1.5, True, None])
    def test_the_limit_must_be_a_count_of_at_least_one(
        self, make_file: WriteFile, limit: object
    ) -> None:
        with pytest.raises(ValueError, match="max_bytes must be a whole number, 1 or more"):
            read_json_file(make_file("a.json", "{}"), "rules", limit)  # type: ignore[arg-type]
