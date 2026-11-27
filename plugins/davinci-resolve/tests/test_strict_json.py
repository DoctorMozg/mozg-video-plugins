"""Strict JSON: what the stock parser lets through and gets wrong is refused, the rest is as is."""

from __future__ import annotations

import json
import sys

import pytest
from dvrkit.strict_json import (
    NonFiniteNumberError,
    RepeatedKeyError,
    StrictJsonError,
    loads_strict,
)

DEEP = 100_000
LARGEST_FLOAT = str(int(sys.float_info.max))


class TestParsing:
    @pytest.mark.parametrize(
        "text",
        [
            '{"a": 1, "b": [1, 2, {"c": null}], "d": {"e": "text"}}',
            "[]",
            "{}",
            '[{"a": 1}, {"a": 2}]',
            '{"a": {"a": {"a": 1}}}',
            "42",
            "-0.0",
            "1.5e3",
            "1e308",
            "1e-999",
            '"text"',
            "null",
            "true",
            '{"NaN": "Infinity", "-Infinity": ["NaN"]}',
        ],
        ids=[
            "mixed",
            "empty list",
            "empty object",
            "same key in sibling objects",
            "same key at three depths",
            "bare integer",
            "negative zero",
            "exponent",
            "largest magnitude kept",
            "underflow to zero",
            "bare string",
            "null",
            "true",
            "non-finite words as text",
        ],
    )
    def test_what_json_loads_gives_is_what_comes_back(self, text: str) -> None:
        assert loads_strict(text) == json.loads(text)

    def test_the_order_of_keys_is_kept(self) -> None:
        loaded = loads_strict('{"b": 1, "a": 2, "c": 3}')

        assert isinstance(loaded, dict)
        assert list(loaded) == ["b", "a", "c"]

    def test_unicode_and_empty_keys_are_ordinary_keys(self) -> None:
        assert loads_strict('{"": 1, "é": 2, "\\u00e8": 3}') == {"": 1, "é": 2, "è": 3}

    def test_floats_come_back_as_floats_and_integers_as_integers(self) -> None:
        loaded = loads_strict("[1, 1.0, 1e0]")

        assert isinstance(loaded, list)
        assert [type(item) for item in loaded] == [int, float, float]

    @pytest.mark.parametrize(
        "literal",
        ["0", "-0", "42", "9" * 308, LARGEST_FLOAT, f"-{LARGEST_FLOAT}"],
        ids=["zero", "negative zero", "small", "308 digits", "largest float", "its negative"],
    )
    def test_an_integer_a_float_can_hold_is_kept_exactly(self, literal: str) -> None:
        loaded = loads_strict(literal)

        assert type(loaded) is int
        assert loaded == int(literal)


class TestRepeatedKeys:
    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ('{"a": 1, "a": 2}', "a"),
            ('{"a": 1, "b": 2, "a": 3}', "a"),
            ('{"outer": {"x": 1, "x": 2}}', "x"),
            ('[{"ok": 1}, {"k": 1, "k": 1}]', "k"),
            ('{"list": [[{"deep": 1, "deep": 2}]]}', "deep"),
            ('{"": 1, "": 2}', ""),
            ('{"a": 1, "\\u0061": 2}', "a"),
        ],
        ids=[
            "adjacent",
            "apart",
            "nested",
            "inside a list",
            "deep inside lists",
            "empty key",
            "same key spelled with an escape",
        ],
    )
    def test_is_refused_and_names_the_key(self, text: str, key: str) -> None:
        with pytest.raises(RepeatedKeyError) as caught:
            loads_strict(text)

        assert caught.value.key == key
        assert str(caught.value) == f"the key {key!r} appears twice in one object"

    def test_the_same_value_twice_is_still_a_repeat(self) -> None:
        with pytest.raises(RepeatedKeyError):
            loads_strict('{"a": 1, "a": 1}')

    def test_is_a_strict_json_error_and_a_value_error(self) -> None:
        with pytest.raises(StrictJsonError) as caught:
            loads_strict('{"a": 1, "a": 2}')

        assert isinstance(caught.value, ValueError)
        assert not isinstance(caught.value, json.JSONDecodeError)


class TestNonFiniteNumbers:
    @pytest.mark.parametrize(
        ("text", "literal"),
        [
            ("NaN", "NaN"),
            ("Infinity", "Infinity"),
            ("-Infinity", "-Infinity"),
            ('{"a": NaN}', "NaN"),
            ("[1, [2, [-Infinity]]]", "-Infinity"),
            ('{"a": {"b": [Infinity]}}', "Infinity"),
            ("1e999", "1e999"),
            ("-1e999", "-1e999"),
            ("[1E400]", "1E400"),
            ('{"a": 1.7976931348623159e308}', "1.7976931348623159e308"),
        ],
        ids=[
            "NaN",
            "Infinity",
            "negative Infinity",
            "NaN in an object",
            "negative Infinity in nested lists",
            "Infinity in nested containers",
            "exponent past a float",
            "negative exponent past a float",
            "capital E past a float",
            "just past the largest float",
        ],
    )
    def test_is_refused_and_names_the_literal(self, text: str, literal: str) -> None:
        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(text)

        assert caught.value.literal == literal
        assert str(caught.value) == f"{literal} is not a finite JSON number"

    @pytest.mark.parametrize("place", ["{}", '{{"a": {{"b": [1, {}]}}}}'], ids=["bare", "nested"])
    @pytest.mark.parametrize(
        "literal",
        [str(10**309), str(-(10**309)), "9" * 309, "1" + "0" * 399, "1" + "0" * 5000],
        ids=["10**309", "its negative", "309 nines", "400 digits", "5001 digits"],
    )
    def test_an_integer_past_a_float_is_refused_in_a_short_message(
        self, literal: str, place: str
    ) -> None:
        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(place.format(literal))

        assert caught.value.literal == literal
        assert len(str(caught.value)) < 80

    def test_a_long_float_literal_is_shown_by_its_start(self) -> None:
        literal = "1" + "0" * 400 + ".5"

        with pytest.raises(NonFiniteNumberError) as caught:
            loads_strict(literal)

        assert caught.value.literal == literal
        assert str(caught.value) == "100000000000... (403 characters) is not a finite JSON number"

    def test_is_a_strict_json_error_and_a_value_error(self) -> None:
        with pytest.raises(StrictJsonError) as caught:
            loads_strict("NaN")

        assert isinstance(caught.value, ValueError)
        assert not isinstance(caught.value, RepeatedKeyError)


class TestRefusedText:
    @pytest.mark.parametrize(
        "text", ["", "   ", "{", '{"a": }', "{'a': 1}", '{"a": 1,}', '{"a": 1} x', "[1, 2", "﻿{}"]
    )
    def test_broken_text_is_the_parsers_own_error(self, text: str) -> None:
        with pytest.raises(json.JSONDecodeError) as caught:
            loads_strict(text)

        assert not isinstance(caught.value, StrictJsonError)

    def test_a_repeat_behind_a_syntax_error_is_never_reached(self) -> None:
        with pytest.raises(json.JSONDecodeError):
            loads_strict('{"a": 1, "a": 2, ')

    @pytest.mark.parametrize("text", ["[" * DEEP, '{"a":' * DEEP, "[" * DEEP + "]" * DEEP])
    def test_nesting_too_deep_to_read_is_refused_as_such(self, text: str) -> None:
        with pytest.raises(
            StrictJsonError, match=r"^the text is nested too deeply to read$"
        ) as caught:
            loads_strict(text)

        # A logged traceback would otherwise repeat the parser's recursion frames.
        assert caught.value.__suppress_context__

    def test_the_parser_still_works_after_a_refused_nesting(self) -> None:
        with pytest.raises(StrictJsonError):
            loads_strict("[" * DEEP)

        assert loads_strict("[[1]]") == [[1]]

    @pytest.mark.parametrize("value", [None, 5, b"{}", ["a"], {"a": 1}])
    def test_what_is_not_text_is_refused_by_type(self, value: object) -> None:
        with pytest.raises(ValueError, match=f"^text must be a str, got {type(value).__name__}$"):
            loads_strict(value)  # type: ignore[arg-type]
