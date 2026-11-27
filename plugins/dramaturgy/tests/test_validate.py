"""Input checks of public functions: what each accepts, what it refuses and what it says."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest
from dramakit.validate import (
    is_number,
    is_whole,
    require_date,
    require_non_negative,
    require_number,
    require_positive,
    require_text,
    require_whole,
)

Check = Callable[[object, str], object]

# A refusal quotes each of these back; an integer past float range is named instead.
NOT_NUMBERS = [
    pytest.param(True, id="bool true"),
    pytest.param(False, id="bool false"),
    pytest.param(float("nan"), id="nan"),
    pytest.param(float("inf"), id="infinity"),
    pytest.param(float("-inf"), id="minus infinity"),
    pytest.param("1", id="text"),
    pytest.param(None, id="none"),
    pytest.param(1 + 2j, id="complex"),
    pytest.param(Decimal("1.5"), id="decimal"),
    pytest.param(Fraction(1, 2), id="fraction"),
    pytest.param([1], id="list"),
]
BEYOND_FLOAT = [
    pytest.param(10**400, id="10**400"),
    pytest.param(-(10**400), id="-10**400"),
    pytest.param(10**5000, id="10**5000"),
]


def message(text: str) -> str:
    return re.escape(text)


class TestIsNumber:
    @pytest.mark.parametrize(
        "value",
        [0, 1, -1, 0.5, -0.5, -0.0, 1e300, 10**300],
        ids=[
            "zero",
            "one",
            "minus one",
            "half",
            "minus half",
            "negative zero",
            "huge float",
            "big int",
        ],
    )
    def test_a_finite_real_is_a_number(self, value: object) -> None:
        assert is_number(value) is True

    @pytest.mark.parametrize("value", [*NOT_NUMBERS, *BEYOND_FLOAT])
    def test_everything_else_is_not(self, value: object) -> None:
        assert is_number(value) is False


class TestIsWhole:
    @pytest.mark.parametrize("value", [0, 1, -7, 10**30])
    def test_integers_are_whole(self, value: object) -> None:
        assert is_whole(value) is True

    @pytest.mark.parametrize(
        "value",
        [True, False, 1.0, 0.5, "1", None, Fraction(2, 1), Decimal(1)],
        ids=["true", "false", "float one", "float half", "text", "none", "fraction", "decimal"],
    )
    def test_nothing_else_is(self, value: object) -> None:
        assert is_whole(value) is False


class TestRequireNumber:
    @pytest.mark.parametrize(("value", "expected"), [(3, 3.0), (-2.5, -2.5), (0, 0.0)])
    def test_returns_a_float(self, value: float, expected: float) -> None:
        result = require_number(value, "gain")

        assert result == expected
        assert isinstance(result, float)

    @pytest.mark.parametrize("value", NOT_NUMBERS)
    def test_refuses_what_is_no_number_and_names_the_value(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=message(f"gain must be a finite number, got {value!r}")
        ):
            require_number(value, "gain")


class TestRequirePositive:
    @pytest.mark.parametrize(
        "value",
        [1, 0.001, 1e-300, 10**20, pytest.param(int(sys.float_info.max), id="largest float")],
    )
    def test_accepts_above_zero_as_a_float(self, value: float) -> None:
        result = require_positive(value, "seconds")

        assert result == float(value)
        assert isinstance(result, float)

    @pytest.mark.parametrize("value", [0, -1, -0.001, 0.0, *NOT_NUMBERS])
    def test_refuses_zero_negatives_and_non_numbers(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=message(f"seconds must be a positive number, got {value!r}")
        ):
            require_positive(value, "seconds")


class TestRequireNonNegative:
    @pytest.mark.parametrize("value", [0, 0.0, 1, 2.5])
    def test_accepts_zero_and_up_as_a_float(self, value: float) -> None:
        result = require_non_negative(value, "offset")

        assert result == float(value)
        assert isinstance(result, float)

    @pytest.mark.parametrize("value", [-1, -0.0001, *NOT_NUMBERS])
    def test_refuses_negatives_and_non_numbers(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=message(f"offset must be a number, 0 or more, got {value!r}")
        ):
            require_non_negative(value, "offset")


class TestRequireWhole:
    @pytest.mark.parametrize(
        ("value", "least", "expected"), [(0, 0, 0), (5, 0, 5), (2, 2, 2), (-3, -5, -3)]
    )
    def test_accepts_at_and_above_the_least(self, value: int, least: int, expected: int) -> None:
        result = require_whole(value, "count", least)

        assert result == expected
        assert type(result) is int

    def test_the_least_defaults_to_zero(self) -> None:
        with pytest.raises(
            ValueError, match=message("count must be a whole number, 0 or more, got -1")
        ):
            require_whole(-1, "count")

    @pytest.mark.parametrize(
        ("value", "least"),
        [(1, 2), (-1, 0), (True, 0), (1.0, 0), ("3", 0), (None, 0), (2.5, 0)],
        ids=["below least", "below zero", "bool", "float", "text", "none", "fraction"],
    )
    def test_refuses_the_rest_and_says_the_least(self, value: object, least: int) -> None:
        expected = f"count must be a whole number, {least} or more, got {value!r}"

        with pytest.raises(ValueError, match=message(expected)):
            require_whole(value, "count", least)


class TestRequireText:
    @pytest.mark.parametrize("value", ["a", " a ", "two words", "ёлка"])
    def test_a_text_with_a_visible_character_is_returned_unchanged(self, value: str) -> None:
        assert require_text(value, "title") == value

    @pytest.mark.parametrize(
        "value",
        ["", " ", "\t\n", "\N{NO-BREAK SPACE}", None, 5, b"x", ["x"]],
        ids=["empty", "space", "tab and newline", "no-break space", "none", "int", "bytes", "list"],
    )
    def test_refuses_blank_and_non_text(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=message(f"title must be a non-empty text, got {value!r}")
        ):
            require_text(value, "title")


class TestRequireDate:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("2026-10-19", date(2026, 10, 19)),
            ("2024-02-29", date(2024, 2, 29)),
            ("0001-01-01", date(1, 1, 1)),
            ("9999-12-31", date(9999, 12, 31)),
        ],
    )
    def test_reads_a_real_day(self, text: str, expected: date) -> None:
        assert require_date(text, "verified_on") == expected

    @pytest.mark.parametrize(
        "text",
        [
            "20261019",
            "2026-W43-1",
            "2026-10-19T00:00:00",
            " 2026-10-19",
            "2026-10-19 ",
            "2026-10-19\n",
            "2026-1-19",
            "2026-10-1",
            "26-10-19",
            "2026/10/19",
            "\N{FULLWIDTH DIGIT TWO}026-10-19",
            "",
            "today",
        ],
        ids=[
            "compact",
            "week date",
            "date time",
            "leading space",
            "trailing space",
            "trailing newline",
            "short month",
            "short day",
            "short year",
            "slashes",
            "full-width digits",
            "empty",
            "word",
        ],
    )
    def test_refuses_other_spellings(self, text: str) -> None:
        with pytest.raises(
            ValueError, match=message(f"verified_on must be a day written YYYY-MM-DD, got {text!r}")
        ):
            require_date(text, "verified_on")

    @pytest.mark.parametrize(
        "value",
        [None, 20261019, date(2026, 10, 19), b"2026-10-19"],
        ids=["none", "int", "date", "bytes"],
    )
    def test_refuses_what_is_not_text(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=message("verified_on must be a day written YYYY-MM-DD")
        ):
            require_date(value, "verified_on")

    @pytest.mark.parametrize(
        "text", ["2026-02-30", "2025-02-29", "2026-13-01", "2026-00-10", "2026-10-32", "0000-01-01"]
    )
    def test_refuses_a_day_that_is_not_on_the_calendar(self, text: str) -> None:
        with pytest.raises(
            ValueError, match=message(f"verified_on is not a real calendar day: {text!r}")
        ):
            require_date(text, "verified_on")


class TestIntegerBeyondFloat:
    @pytest.mark.parametrize(
        ("check", "value"),
        [
            (require_number, 10**400),
            (require_positive, 10**400),
            (require_non_negative, 10**400),
            (require_whole, -(10**400)),
            (require_text, 10**400),
            (require_date, 10**400),
            (require_number, 10**5000),
            (require_whole, -(10**5000)),
        ],
        ids=[
            "number",
            "positive",
            "non-negative",
            "whole",
            "text",
            "date",
            "number past the digit limit",
            "whole past the digit limit",
        ],
    )
    def test_a_refusal_names_it_in_place_of_its_digits(self, check: Check, value: int) -> None:
        with pytest.raises(ValueError, match="beyond the range of a float") as caught:
            check(value, "x")

        assert len(str(caught.value)) < 100
        assert "Exceeds the limit" not in str(caught.value)


class TestNumpyScalars:
    def test_numpy_numbers_are_numbers_and_counts_come_back_as_plain_ints(self) -> None:
        np = pytest.importorskip("numpy")

        assert is_number(np.float64(1.5)) is True
        assert is_number(np.float32(1.5)) is True
        assert is_number(np.int64(4)) is True
        assert is_number(np.float64("nan")) is False
        assert is_number(np.float32("inf")) is False
        assert is_number(np.True_) is False
        assert is_whole(np.int64(3)) is True
        assert is_whole(np.float64(3.0)) is False
        assert type(require_whole(np.int64(3), "count")) is int
        assert type(require_positive(np.float32(2.5), "seconds")) is float
