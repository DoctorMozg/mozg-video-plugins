"""The identity of a request input: what makes two inputs the same, and what cannot be hashed."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from types import MappingProxyType

import pytest
from falkit.request_hash import canonical_input, input_sha256


class TestCanonicalInput:
    def test_keys_are_sorted_and_no_whitespace_is_left(self) -> None:
        assert canonical_input({"b": 1, "a": [1, 2], "c": "x y"}) == '{"a":[1,2],"b":1,"c":"x y"}'

    def test_keys_are_sorted_at_every_depth(self) -> None:
        nested = {"outer": {"z": 1, "a": {"y": 2, "b": 3}}}

        assert canonical_input(nested) == '{"outer":{"a":{"b":3,"y":2},"z":1}}'

    def test_the_order_of_a_list_is_part_of_the_input(self) -> None:
        assert canonical_input({"a": [1, 2]}) != canonical_input({"a": [2, 1]})

    def test_the_text_is_plain_ascii_whatever_the_input_holds(self) -> None:
        text = canonical_input({"prompt": "caf\N{LATIN SMALL LETTER E WITH ACUTE} \N{SNOWMAN}"})

        assert text == '{"prompt":"caf\\u00e9 \\u2603"}'
        assert text.isascii()

    def test_a_read_only_mapping_is_read_like_a_dict(self) -> None:
        assert canonical_input(MappingProxyType({"a": 1})) == '{"a":1}'

    @pytest.mark.parametrize("value", [[], "text", None, 3, ("a", 1)])
    def test_an_input_that_is_no_object_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the input must be an object, got"):
            canonical_input(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "value",
        [
            {"a": float("nan")},
            {"a": float("inf")},
            {"a": {1, 2}},
            {"a": b"bytes"},
            {"a": 1, 2: 3},
        ],
        ids=["nan", "infinity", "set", "bytes", "mixed key types"],
    )
    def test_a_value_json_cannot_hold_is_refused_with_the_reason(
        self, value: Mapping[str, object]
    ) -> None:
        with pytest.raises(ValueError, match="the input cannot be written as JSON") as caught:
            canonical_input(value)

        assert isinstance(caught.value.__cause__, ValueError | TypeError)


class TestInputSha256:
    def test_it_is_the_sha256_of_the_canonical_text(self) -> None:
        expected = hashlib.sha256(b'{"a":1,"b":2}').hexdigest()

        assert input_sha256({"b": 2, "a": 1}) == expected

    def test_it_is_64_lowercase_hex_digits(self) -> None:
        assert re.fullmatch(r"[0-9a-f]{64}", input_sha256({}))

    def test_the_order_of_the_keys_does_not_change_it(self) -> None:
        assert input_sha256({"a": 1, "b": {"c": 2, "d": 3}}) == input_sha256(
            {"b": {"d": 3, "c": 2}, "a": 1}
        )

    @pytest.mark.parametrize(
        ("left", "right"),
        [
            ({"a": 1}, {"a": 2}),
            ({"a": 1}, {"b": 1}),
            ({"a": 1}, {"a": 1, "b": None}),
            ({"a": 1}, {"a": 1.0}),
            ({"a": "1"}, {"a": 1}),
            ({"a": True}, {"a": 1}),
            ({"a": ""}, {"a": None}),
        ],
        ids=["value", "key", "extra key", "int and float", "text and number", "bool", "null"],
    )
    def test_any_difference_in_the_input_changes_it(
        self, left: Mapping[str, object], right: Mapping[str, object]
    ) -> None:
        assert input_sha256(left) != input_sha256(right)

    def test_a_lone_surrogate_in_a_prompt_still_gives_a_hash(self) -> None:
        assert re.fullmatch(r"[0-9a-f]{64}", input_sha256({"prompt": "broken \ud800 text"}))

    def test_an_input_that_cannot_be_hashed_is_refused_not_hashed_loosely(self) -> None:
        with pytest.raises(ValueError, match="cannot be written as JSON"):
            input_sha256({"a": float("nan")})
