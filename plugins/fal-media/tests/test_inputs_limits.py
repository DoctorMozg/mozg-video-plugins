"""The size limits of the input check: where each one breaks, what it says and what it ignores."""

from __future__ import annotations

import pytest
from falkit.inputs_limits import LIMIT_KEYWORDS, LIMITS, limit_problems, limit_text

BY_KEYWORD = {limit.keyword: limit for limit in LIMITS}
# Every keyword at once, so that a value meets exactly the ones that bound its own kind of size.
EVERY_LIMIT = {
    "minimum": 5,
    "maximum": 5,
    "exclusiveMinimum": 5,
    "exclusiveMaximum": 5,
    "minLength": 5,
    "maxLength": 1,
    "minItems": 5,
    "maxItems": 1,
}


class TestNumbers:
    @pytest.mark.parametrize(
        ("keyword", "bound", "value", "message"),
        [
            ("minimum", 3000, 2999, "must be at least 3000, got 2999"),
            ("minimum", 3000, 0, "must be at least 3000, got 0"),
            ("minimum", 0.5, 0.25, "must be at least 0.5, got 0.25"),
            ("minimum", 3000, -1e9, "must be at least 3000, got -1000000000.0"),
            ("maximum", 600000, 600001, "must be at most 600000, got 600001"),
            ("maximum", 1.2, 1.2000001, "must be at most 1.2, got 1.2000001"),
            ("exclusiveMinimum", 0, 0, "must be above 0, got 0"),
            ("exclusiveMinimum", 0, -0.5, "must be above 0, got -0.5"),
            ("exclusiveMaximum", 10, 10, "must be below 10, got 10"),
            ("exclusiveMaximum", 10, 11.5, "must be below 10, got 11.5"),
        ],
    )
    def test_a_number_past_the_bound_is_refused_with_the_bound_and_the_number(
        self, keyword: str, bound: float, value: float, message: str
    ) -> None:
        assert limit_problems({keyword: bound}, value) == [message]

    @pytest.mark.parametrize(
        ("keyword", "bound", "value"),
        [
            ("minimum", 3000, 3000),
            ("minimum", 3000, 3000.0),
            ("minimum", 3000, 3000.5),
            ("maximum", 600000, 600000),
            ("maximum", 1.2, 1.2),
            ("maximum", 600000, -5),
            ("exclusiveMinimum", 0, 0.001),
            ("exclusiveMinimum", 0, 1),
            ("exclusiveMaximum", 10, 9.999),
            ("exclusiveMaximum", 10, -10),
        ],
    )
    def test_a_number_on_or_inside_the_bound_passes(
        self, keyword: str, bound: float, value: float
    ) -> None:
        assert limit_problems({keyword: bound}, value) == []

    def test_a_number_that_breaks_two_bounds_gets_both_messages_in_a_fixed_order(self) -> None:
        shape = {"exclusiveMinimum": 10, "minimum": 10}

        assert limit_problems(shape, 5) == ["must be at least 10, got 5", "must be above 10, got 5"]

    def test_a_number_inside_the_range_passes(self) -> None:
        assert limit_problems({"minimum": 1, "maximum": 4}, 2) == []


class TestTexts:
    @pytest.mark.parametrize(
        ("keyword", "bound", "value", "message"),
        [
            ("minLength", 3, "ab", "must have at least 3 characters, got 2"),
            ("minLength", 3, "", "must have at least 3 characters, got 0"),
            ("minLength", 1, "", "must have at least 1 character, got 0"),
            ("maxLength", 5, "abcdef", "must have at most 5 characters, got 6"),
            ("maxLength", 1, "ab", "must have at most 1 character, got 2"),
            ("maxLength", 0, "a", "must have at most 0 characters, got 1"),
        ],
    )
    def test_a_text_past_the_bound_is_refused_with_the_bound_and_the_length(
        self, keyword: str, bound: int, value: str, message: str
    ) -> None:
        assert limit_problems({keyword: bound}, value) == [message]

    @pytest.mark.parametrize(
        ("keyword", "bound", "value"),
        [
            ("minLength", 3, "abc"),
            ("minLength", 3, "abcd"),
            ("minLength", 0, ""),
            ("maxLength", 5, "abcde"),
            ("maxLength", 5, ""),
            ("maxLength", 1, "\U0001f600"),
            ("maxLength", 2, "é"),
        ],
    )
    def test_a_text_on_or_inside_the_bound_passes_counting_characters_not_bytes(
        self, keyword: str, bound: int, value: str
    ) -> None:
        assert limit_problems({keyword: bound}, value) == []

    def test_a_decimal_bound_of_one_still_reads_as_singular(self) -> None:
        assert limit_problems({"minLength": 1.0}, "") == ["must have at least 1.0 character, got 0"]


class TestLists:
    @pytest.mark.parametrize(
        ("keyword", "bound", "value", "message"),
        [
            ("minItems", 2, [1], "must have at least 2 items, got 1"),
            ("minItems", 1, [], "must have at least 1 item, got 0"),
            ("maxItems", 2, [1, 2, 3], "must have at most 2 items, got 3"),
            ("maxItems", 1, [1, 2], "must have at most 1 item, got 2"),
            ("maxItems", 2, (1, 2, 3), "must have at most 2 items, got 3"),
        ],
    )
    def test_a_list_past_the_bound_is_refused_with_the_bound_and_the_count(
        self, keyword: str, bound: int, value: list[int], message: str
    ) -> None:
        assert limit_problems({keyword: bound}, value) == [message]

    @pytest.mark.parametrize(
        ("keyword", "bound", "value"),
        [
            ("minItems", 2, [1, 2]),
            ("minItems", 0, []),
            ("maxItems", 2, [1, 2]),
            ("maxItems", 2, []),
        ],
    )
    def test_a_list_on_or_inside_the_bound_passes(
        self, keyword: str, bound: int, value: list[int]
    ) -> None:
        assert limit_problems({keyword: bound}, value) == []


class TestWhatEachKeywordBounds:
    def test_a_number_meets_only_the_limits_of_a_value(self) -> None:
        assert limit_problems(EVERY_LIMIT, 7) == [
            "must be at most 5, got 7",
            "must be below 5, got 7",
        ]

    def test_a_text_meets_only_the_limits_of_a_length(self) -> None:
        assert limit_problems(EVERY_LIMIT, "abc") == [
            "must have at least 5 characters, got 3",
            "must have at most 1 character, got 3",
        ]

    def test_a_list_meets_only_the_limits_of_a_count(self) -> None:
        assert limit_problems(EVERY_LIMIT, [1, 2, 3]) == [
            "must have at least 5 items, got 3",
            "must have at most 1 item, got 3",
        ]

    @pytest.mark.parametrize(
        "value", [None, True, False, {}, {"a": 1}, float("nan"), float("inf"), object()]
    )
    def test_a_value_with_no_size_meets_no_limit(self, value: object) -> None:
        assert limit_problems(EVERY_LIMIT, value) == []

    def test_a_shape_with_no_limit_keyword_has_nothing_to_say(self) -> None:
        shape = {"type": "integer", "default": 1, "description": "x"}

        assert limit_problems(shape, 10**9) == []


class TestBoundsThatAreNoNumbers:
    @pytest.mark.parametrize("keyword", LIMIT_KEYWORDS)
    @pytest.mark.parametrize("bound", ["5", True, False, None, [5], {"a": 5}, float("nan")])
    def test_a_bound_that_is_no_finite_number_is_left_out(
        self, keyword: str, bound: object
    ) -> None:
        values = [-(10**9), 10**9, "", "x" * 50, [], list(range(50))]

        assert [limit_problems({keyword: bound}, value) for value in values] == [[]] * len(values)


class TestTheKeywords:
    def test_there_are_eight_in_a_fixed_order(self) -> None:
        assert LIMIT_KEYWORDS == (
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "exclusiveMaximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
        )

    def test_each_keyword_has_its_own_limit(self) -> None:
        assert list(BY_KEYWORD) == list(LIMIT_KEYWORDS)


class TestLimitText:
    @pytest.mark.parametrize(
        ("keyword", "bound", "text"),
        [
            ("minimum", 3000, ">= 3000"),
            ("maximum", 600000, "<= 600000"),
            ("exclusiveMinimum", 0, "> 0"),
            ("exclusiveMaximum", 10, "< 10"),
            ("minLength", 3, "length >= 3"),
            ("maxLength", 50000, "length <= 50000"),
            ("minItems", 1, "items >= 1"),
            ("maxItems", 16, "items <= 16"),
            ("maximum", 1.5, "<= 1.5"),
            ("minimum", -2, ">= -2"),
        ],
    )
    def test_a_limit_reads_as_the_table_shows_it(
        self, keyword: str, bound: float, text: str
    ) -> None:
        assert limit_text(BY_KEYWORD[keyword], bound) == text
