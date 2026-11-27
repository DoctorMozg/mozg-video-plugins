"""Input checks: what counts as a number, a count or a text, and what the refusals say."""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction

import pytest
from falkit.validate import (
    is_number,
    is_sha256,
    is_whole,
    require_day,
    require_non_negative,
    require_positive,
    require_text,
    require_whole,
)

NO_BREAK_SPACE = chr(0xA0)
ZERO_WIDTH_SPACE = chr(0x200B)
NO_NUMBERS = [
    None,
    "1",
    "",
    [1.0],
    (1,),
    {"a": 1},
    True,
    False,
    Decimal("1.5"),
    Fraction(1, 3),
    math.nan,
    math.inf,
    -math.inf,
]
BEYOND_FLOAT = [10**400, -(10**400)]
NUMBERS = [0, 1, -7, 0.0, -0.0, 2.5, -1e-300, 1e300, 10**30]
COUNTS = [0, 1, -7, 10**30]
NO_COUNTS = [None, "3", 2.0, 2.5, True, False, Fraction(4, 2), Decimal(2), [3]]
DAY = date(2026, 10, 24)
SHA = "0123456789abcdef" * 4


def says(call: Callable[[], object], message: str) -> None:
    """The call is refused with exactly this message."""
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        call()


class TestIsNumber:
    @pytest.mark.parametrize("value", NUMBERS, ids=repr)
    def test_finite_ints_and_floats_are_numbers(self, value: object) -> None:
        assert is_number(value) is True

    @pytest.mark.parametrize("value", [*NO_NUMBERS, *BEYOND_FLOAT], ids=repr)
    def test_everything_else_is_not(self, value: object) -> None:
        assert is_number(value) is False

    def test_numpy_scalars_follow_the_same_rule(self) -> None:
        np = pytest.importorskip("numpy")

        assert is_number(np.float32(1.5)) is True
        assert is_number(np.float64(-2.0)) is True
        assert is_number(np.int64(4)) is True
        assert is_number(np.float64("nan")) is False
        assert is_number(np.float32("inf")) is False
        assert is_number(np.True_) is False


class TestIsWhole:
    @pytest.mark.parametrize("value", COUNTS, ids=repr)
    def test_integers_are_counts(self, value: object) -> None:
        assert is_whole(value) is True

    @pytest.mark.parametrize("value", NO_COUNTS, ids=repr)
    def test_a_bool_a_float_or_a_text_is_not(self, value: object) -> None:
        assert is_whole(value) is False

    def test_numpy_integers_follow_the_same_rule(self) -> None:
        np = pytest.importorskip("numpy")

        assert is_whole(np.int64(4)) is True
        assert is_whole(np.uint8(0)) is True
        assert is_whole(np.float64(2.0)) is False
        assert is_whole(np.True_) is False


class TestRequirePositive:
    @pytest.mark.parametrize("value", [1, 0.001, 1e300, 10**30])
    def test_a_number_above_zero_comes_back_as_a_float(self, value: float) -> None:
        assert require_positive(value, "rate") == float(value)
        assert isinstance(require_positive(value, "rate"), float)

    @pytest.mark.parametrize("value", [0, 0.0, -0.0, -1, -1e-300, *NO_NUMBERS], ids=repr)
    def test_zero_a_negative_and_a_non_number_are_refused_with_the_value_shown(
        self, value: object
    ) -> None:
        says(
            lambda: require_positive(value, "rate"),
            f"rate must be a positive number, got {value!r}",
        )


class TestRequireNonNegative:
    @pytest.mark.parametrize("value", [0, 0.0, -0.0, 1, 2.5, 10**30])
    def test_zero_and_above_are_taken(self, value: float) -> None:
        assert require_non_negative(value, "usd") == float(value)

    @pytest.mark.parametrize("value", [-1, -1e-300, -(10**30), *NO_NUMBERS], ids=repr)
    def test_a_negative_and_a_non_number_are_refused(self, value: object) -> None:
        says(
            lambda: require_non_negative(value, "usd"),
            f"usd must be a number, 0 or more, got {value!r}",
        )


class TestRequireWhole:
    @pytest.mark.parametrize(("value", "least"), [(0, 0), (1, 1), (5, 5), (10**30, 0), (-3, -5)])
    def test_a_count_at_or_above_the_least_is_taken(self, value: int, least: int) -> None:
        assert require_whole(value, "count", least) == value

    def test_the_least_defaults_to_zero(self) -> None:
        says(lambda: require_whole(-1, "count"), "count must be a whole number, 0 or more, got -1")

    @pytest.mark.parametrize(("value", "least"), [(4, 5), (0, 1), (-6, -5)])
    def test_a_count_below_the_least_is_refused_with_the_least_shown(
        self, value: int, least: int
    ) -> None:
        says(
            lambda: require_whole(value, "count", least),
            f"count must be a whole number, {least} or more, got {value!r}",
        )

    @pytest.mark.parametrize("value", NO_COUNTS, ids=repr)
    def test_a_non_count_is_refused(self, value: object) -> None:
        says(
            lambda: require_whole(value, "count"),
            f"count must be a whole number, 0 or more, got {value!r}",
        )


class TestRequireText:
    @pytest.mark.parametrize(
        "value", ["a", " a ", "two words", "\N{LATIN SMALL LETTER E WITH ACUTE}", "0"]
    )
    def test_a_text_with_something_in_it_comes_back_unchanged(self, value: str) -> None:
        assert require_text(value, "name") == value

    @pytest.mark.parametrize(
        "value",
        ["", " ", "\t\n", NO_BREAK_SPACE, None, 5, ["a"], b"a"],
        ids=repr,
    )
    def test_empty_blank_and_non_text_are_refused(self, value: object) -> None:
        says(lambda: require_text(value, "name"), f"name must be a non-empty text, got {value!r}")

    def test_a_zero_width_space_counts_as_text(self) -> None:
        # str.strip does not treat it as whitespace; the check follows the stock behaviour.
        assert require_text(ZERO_WIDTH_SPACE, "name") == ZERO_WIDTH_SPACE


class TestRequireDay:
    def test_a_date_comes_back_as_the_same_object(self) -> None:
        assert require_day(DAY, "day") is DAY

    @pytest.mark.parametrize("value", [datetime(2026, 10, 24), "2026-10-24", 5, None], ids=repr)
    def test_a_datetime_a_text_a_number_and_none_are_refused_with_the_value_shown(
        self, value: object
    ) -> None:
        says(
            lambda: require_day(value, "when"),
            f"when must be a date without a time, got {value!r}",
        )


class TestIntegerBeyondFloatRange:
    @pytest.mark.parametrize("digits", [400, 5000])
    @pytest.mark.parametrize(
        ("check", "sign", "start"),
        [
            (require_positive, 1, "x must be a positive number"),
            (require_non_negative, 1, "x must be a number, 0 or more"),
            (require_whole, -1, "x must be a whole number, 0 or more"),
            (require_text, 1, "x must be a non-empty text"),
            (require_day, 1, "x must be a date without a time"),
        ],
        ids=["positive", "non-negative", "whole", "text", "day"],
    )
    def test_the_refusal_names_it_instead_of_printing_its_digits(
        self, check: Callable[[object, str], object], sign: int, start: str, digits: int
    ) -> None:
        # Past 4300 digits repr itself raises, which would replace the intended refusal.
        says(
            lambda: check(sign * 10**digits, "x"),
            f"{start}, got an integer beyond the range of a float",
        )

    def test_the_largest_float_written_as_an_integer_is_still_a_number(self) -> None:
        assert require_positive(int(sys.float_info.max), "x") == sys.float_info.max


class TestIsSha256:
    def test_sixty_four_lowercase_hex_digits_are_a_hash(self) -> None:
        assert is_sha256(SHA)

    @pytest.mark.parametrize(
        "value",
        [
            SHA.upper(),
            SHA[:-1],
            SHA + "0",
            "g" + SHA[1:],
            f" {SHA}",
            f"{SHA}\n",
            "",
            None,
            5,
            SHA.encode(),
            [SHA],
        ],
        ids=[
            "capitals",
            "one digit short",
            "one digit long",
            "not hex",
            "leading blank",
            "trailing newline",
            "empty",
            "none",
            "number",
            "bytes",
            "list",
        ],
    )
    def test_anything_else_is_not(self, value: object) -> None:
        assert not is_sha256(value)
