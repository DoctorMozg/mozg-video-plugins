"""Input checks: what counts as a number, a count or a text, and what the refusals say."""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest
from dvrkit.validate import (
    is_number,
    is_whole,
    require_non_negative,
    require_number,
    require_positive,
    require_size,
    require_text,
    require_whole,
    shown,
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
    np.True_,
    Decimal("1.5"),
    Fraction(1, 3),
    math.nan,
    math.inf,
    -math.inf,
    np.float64("nan"),
    np.float32("inf"),
]
# Named ids, as repr refuses an integer of more than 4,300 digits.
PAST_A_FLOAT = [
    pytest.param(10**400, id="10**400"),
    pytest.param(-(10**400), id="-(10**400)"),
    pytest.param(10**5000, id="10**5000"),
]
NUMBERS = [
    0,
    1,
    -7,
    0.0,
    -0.0,
    2.5,
    -1e-300,
    1e300,
    10**30,
    np.float32(1.5),
    np.float64(-2.0),
    np.int64(4),
    np.int8(-3),
]
COUNTS = [0, 1, -7, 10**30, np.int64(4), np.uint8(200)]
NO_COUNTS = [None, "3", 2.0, 2.5, True, False, np.True_, Fraction(4, 2), Decimal(2), [3]]


PAST = "an integer beyond the range of a float"


def says(call: Callable[[], object], message: str) -> None:
    """The call is refused with exactly this message."""
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        call()


class TestIsNumber:
    @pytest.mark.parametrize("value", NUMBERS, ids=repr)
    def test_finite_numbers_of_any_kind_are_numbers(self, value: object) -> None:
        assert is_number(value) is True

    @pytest.mark.parametrize("value", [*NO_NUMBERS, *PAST_A_FLOAT], ids=repr)
    def test_everything_else_is_not(self, value: object) -> None:
        assert is_number(value) is False


class TestIsWhole:
    @pytest.mark.parametrize("value", COUNTS, ids=repr)
    def test_integers_of_any_kind_are_whole(self, value: object) -> None:
        assert is_whole(value) is True

    @pytest.mark.parametrize("value", NO_COUNTS, ids=repr)
    def test_a_float_a_bool_or_a_text_is_not(self, value: object) -> None:
        assert is_whole(value) is False


class TestRequireNumber:
    @pytest.mark.parametrize("value", NUMBERS, ids=repr)
    def test_gives_the_number_back_as_a_float(self, value: object) -> None:
        result = require_number(value, "gain")

        assert type(result) is float
        assert result == float(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", NO_NUMBERS, ids=repr)
    def test_refuses_what_is_no_number_and_names_it(self, value: object) -> None:
        says(lambda: require_number(value, "gain"), f"gain must be a finite number, got {value!r}")


class TestRequirePositive:
    @pytest.mark.parametrize(("value", "expected"), [(1, 1.0), (0.001, 0.001), (1e300, 1e300)])
    def test_accepts_numbers_above_zero(self, value: float, expected: float) -> None:
        result = require_positive(value, "timeout")

        assert type(result) is float
        assert result == expected

    def test_the_smallest_float_above_zero_is_positive(self) -> None:
        assert require_positive(math.nextafter(0.0, 1.0), "timeout") > 0

    @pytest.mark.parametrize("value", [0, 0.0, -0.0, -1, -1e-300, np.float32(0)], ids=repr)
    def test_zero_and_below_are_refused(self, value: object) -> None:
        says(
            lambda: require_positive(value, "timeout"),
            f"timeout must be a positive number, got {value!r}",
        )

    @pytest.mark.parametrize("value", NO_NUMBERS, ids=repr)
    def test_what_is_no_number_is_refused_with_the_same_words(self, value: object) -> None:
        says(
            lambda: require_positive(value, "timeout"),
            f"timeout must be a positive number, got {value!r}",
        )


class TestRequireNonNegative:
    @pytest.mark.parametrize(("value", "expected"), [(0, 0.0), (0.0, 0.0), (-0.0, 0.0), (2, 2.0)])
    def test_accepts_zero_and_above(self, value: float, expected: float) -> None:
        result = require_non_negative(value, "poll_s")

        assert type(result) is float
        assert result == expected

    @pytest.mark.parametrize("value", [-1, -1e-300, math.nextafter(0.0, -1.0)], ids=repr)
    def test_anything_below_zero_is_refused(self, value: float) -> None:
        says(
            lambda: require_non_negative(value, "poll_s"),
            f"poll_s must be a number, 0 or more, got {value!r}",
        )

    @pytest.mark.parametrize("value", NO_NUMBERS, ids=repr)
    def test_what_is_no_number_is_refused_with_the_same_words(self, value: object) -> None:
        says(
            lambda: require_non_negative(value, "poll_s"),
            f"poll_s must be a number, 0 or more, got {value!r}",
        )


class TestRequireWhole:
    @pytest.mark.parametrize("value", [0, 1, 99, np.int64(5), 10**30], ids=repr)
    def test_gives_the_count_back_as_an_int(self, value: object) -> None:
        result = require_whole(value, "frames")

        assert type(result) is int
        assert result == int(value)  # type: ignore[call-overload]

    def test_the_lower_limit_is_zero_unless_told(self) -> None:
        assert require_whole(0, "frames") == 0
        says(
            lambda: require_whole(-1, "frames"),
            "frames must be a whole number, 0 or more, got -1",
        )

    @pytest.mark.parametrize(("value", "least"), [(1, 1), (5, 5), (-3, -3), (0, 0), (9, 2)])
    def test_the_lower_limit_itself_is_accepted(self, value: int, least: int) -> None:
        assert require_whole(value, "n", least=least) == value

    @pytest.mark.parametrize(("value", "least"), [(0, 1), (4, 5), (-4, -3), (-1, 0)])
    def test_one_below_the_lower_limit_is_refused(self, value: int, least: int) -> None:
        says(
            lambda: require_whole(value, "n", least=least),
            f"n must be a whole number, {least} or more, got {value}",
        )

    @pytest.mark.parametrize("value", NO_COUNTS, ids=repr)
    def test_what_is_no_count_is_refused_and_named(self, value: object) -> None:
        says(
            lambda: require_whole(value, "frames", least=1),
            f"frames must be a whole number, 1 or more, got {value!r}",
        )


class TestRequireText:
    @pytest.mark.parametrize(
        "value", ["a", " a ", "голос", f"tone{ZERO_WIDTH_SPACE}", "0", f"{NO_BREAK_SPACE}x"]
    )
    def test_gives_the_text_back_untouched(self, value: str) -> None:
        assert require_text(value, "name") == value

    @pytest.mark.parametrize(
        "value", ["", " ", "\n\t", NO_BREAK_SPACE, None, 3, b"x", ["a"]], ids=repr
    )
    def test_blank_or_not_text_is_refused_and_named(self, value: object) -> None:
        says(
            lambda: require_text(value, "name"),
            f"name must be a non-empty text, got {value!r}",
        )


class TestIntegersPastAFloat:
    @pytest.mark.parametrize("magnitude", [10**400, 10**5000], ids=["10**400", "10**5000"])
    @pytest.mark.parametrize(
        ("check", "sign"),
        [
            (require_number, 1),
            (require_number, -1),
            (require_positive, 1),
            (require_non_negative, 1),
            (require_whole, -1),
            (require_text, 1),
        ],
        ids=["number", "negative number", "positive", "non-negative", "whole", "text"],
    )
    def test_are_named_in_a_short_refusal(
        self, check: Callable[[object, str], object], sign: int, magnitude: int
    ) -> None:
        with pytest.raises(
            ValueError, match=r"got an integer beyond the range of a float$"
        ) as error:
            check(sign * magnitude, "x")

        assert "Exceeds the limit" not in str(error.value)
        assert len(str(error.value)) < 100

    def test_the_largest_whole_float_is_still_a_number(self) -> None:
        assert require_positive(int(sys.float_info.max), "x") == sys.float_info.max

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ((10**400, 0), f"size must be two whole numbers of at least 1, got ({PAST}, 0)"),
            ([0, 10**5000], f"size must be two whole numbers of at least 1, got [0, {PAST}]"),
            ((10**5000,), f"size must be (width, height), got ({PAST},)"),
            ((1, 2, (3, -(10**400))), f"size must be (width, height), got (1, 2, (3, {PAST}))"),
        ],
        ids=["pair", "list", "one-tuple", "nested"],
    )
    def test_a_size_names_them_member_by_member(self, value: object, message: str) -> None:
        says(lambda: require_size(value), message)


class TestShown:
    @pytest.mark.parametrize(
        "value", [None, "a b", 5, 2.5, (1,), (), [1, (2, "x")], {"k": 1}], ids=repr
    )
    def test_a_value_without_an_integer_past_a_float_is_its_repr(self, value: object) -> None:
        assert shown(value) == repr(value)

    @pytest.mark.parametrize("value", [10**400, -(10**400), 10**5000], ids=["+", "-", "5000"])
    def test_an_integer_past_a_float_is_named(self, value: object) -> None:
        assert shown(value) == PAST


class TestRequireSize:
    @pytest.mark.parametrize(
        "value", [(1080, 1920), [1080, 1920], (1, 1), (np.int64(64), np.int32(36))], ids=repr
    )
    def test_gives_a_pair_of_ints_back(self, value: object) -> None:
        width, height = require_size(value)

        assert (type(width), type(height)) == (int, int)

    def test_keeps_the_order_width_then_height(self) -> None:
        assert require_size((1080, 1920)) == (1080, 1920)

    @pytest.mark.parametrize("value", [(0, 5), (5, 0), (-1, 5), (5, -1), (0, 0)])
    def test_a_side_below_one_is_refused(self, value: tuple[int, int]) -> None:
        says(
            lambda: require_size(value),
            f"size must be two whole numbers of at least 1, got {value!r}",
        )

    @pytest.mark.parametrize(
        "value", [(1.0, 2), (2, 1.5), (True, 2), (2, False), ("1", 2), (None, 2)], ids=repr
    )
    def test_a_side_that_is_no_count_is_refused(self, value: tuple[object, object]) -> None:
        says(
            lambda: require_size(value),
            f"size must be two whole numbers of at least 1, got {value!r}",
        )

    @pytest.mark.parametrize(
        "value", [None, 5, "ab", (1,), (1, 2, 3), [], {1: 2}, {1, 2}], ids=repr
    )
    def test_anything_but_a_pair_is_refused(self, value: object) -> None:
        says(lambda: require_size(value), f"size must be (width, height), got {value!r}")

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ((10**400, 5), f"({PAST}, 5)"),
            ([5, -(10**400)], f"[5, {PAST}]"),
            ((np.int64(5), 10**309), f"(np.int64(5), {PAST})"),
        ],
        ids=["width", "negative height", "numpy width"],
    )
    def test_a_side_past_a_float_is_refused(self, value: object, message: str) -> None:
        says(
            lambda: require_size(value),
            f"size must be two whole numbers of at least 1, got {message}",
        )

    def test_the_largest_whole_float_is_still_a_side(self) -> None:
        side = int(sys.float_info.max)

        assert require_size((side, 1)) == (side, 1)

    def test_the_name_is_the_callers(self) -> None:
        says(
            lambda: require_size((0, 0), "plate_size"),
            "plate_size must be two whole numbers of at least 1, got (0, 0)",
        )
