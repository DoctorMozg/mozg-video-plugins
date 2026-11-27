"""The tolerance for float noise: seconds that are the same, and whole numbers that forgive it."""

from __future__ import annotations

import pytest
from dramakit.band import Band
from dramakit.tolerance import EPSILON, same_second, whole_above, whole_below, within

NOT_NUMBERS = [None, "2", True, float("nan"), float("inf"), -float("inf")]


class TestSameSecond:
    @pytest.mark.parametrize(
        ("left", "right"),
        [(8, 8), (8, 8.0000005), (8.0000005, 8), (0.1 + 0.2, 0.3), (0, 0), (0, EPSILON)],
    )
    def test_seconds_a_float_apart_are_the_same(self, left: float, right: float) -> None:
        assert same_second(left, right)

    @pytest.mark.parametrize(
        ("left", "right"),
        [(8, 8.00001), (8.00001, 8), (8, 8.0000015), (8, 7), (0, 0.001), (-1, 1)],
    )
    def test_seconds_further_apart_are_not(self, left: float, right: float) -> None:
        assert not same_second(left, right)


class TestWithin:
    @pytest.mark.parametrize(
        "value", [10, 15.5, 120, 9.9999995, 120.0000005, 10 - EPSILON, 120 + EPSILON]
    )
    def test_a_value_in_the_band_or_a_float_hair_off_its_ends_is_within(self, value: float) -> None:
        assert within(Band(10, 120), value)

    @pytest.mark.parametrize(
        "value", [9.99, 9.99999, 9.9999985, 120.0000015, 120.00001, 120.01, -1, 0]
    )
    def test_a_value_further_off_is_not(self, value: float) -> None:
        assert not within(Band(10, 120), value)


class TestWholeNumbers:
    @pytest.mark.parametrize(
        ("value", "below"),
        [
            (2.0, 2),
            (1.9999999, 2),
            (2.0000004, 2),
            (2.1, 2),
            (2.9, 2),
            (0.667, 0),
            (0, 0),
            (29.999999999999996, 30),
            (-0.5, -1),
            (-2.0000004, -2),
        ],
    )
    def test_below_rounds_down_but_not_a_float_that_missed_a_whole_number(
        self, value: float, below: int
    ) -> None:
        assert whole_below(value) == below

    @pytest.mark.parametrize(
        ("value", "above"),
        [
            (2.0, 2),
            (1.9999999, 2),
            (2.0000004, 2),
            (2.1, 3),
            (2.9, 3),
            (0.667, 1),
            (0, 0),
            (29.999999999999996, 30),
            (55.00000000000001, 55),
            (-0.5, 0),
            (-1.9999999, -2),
        ],
    )
    def test_above_rounds_up_but_not_a_float_that_overshot_a_whole_number(
        self, value: float, above: int
    ) -> None:
        assert whole_above(value) == above

    @pytest.mark.parametrize(
        ("value", "below", "above"),
        [(2.000002, 2, 3), (1.999998, 1, 2)],
    )
    def test_a_number_further_than_the_tolerance_from_a_whole_one_is_not_forgiven(
        self, value: float, below: int, above: int
    ) -> None:
        assert (whole_below(value), whole_above(value)) == (below, above)

    def test_a_product_that_floats_land_a_hair_off_still_gives_the_whole_number(self) -> None:
        # 0.29 * 100 is 28.999999999999996 and 0.1 * 30 is 3.0000000000000004.
        assert (whole_below(0.29 * 100), whole_above(0.1 * 30)) == (29, 3)

    def test_a_price_that_floats_cannot_divide_evenly_still_fits_its_whole_count(self) -> None:
        # 0.3 / 0.1 is 2.9999999999999996, and three beats of 0.1 s do fit in 0.3 s.
        assert whole_below(0.3 / 0.1) == 3

    @pytest.mark.parametrize("value", NOT_NUMBERS)
    def test_something_that_is_no_number_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match="the value to round down must be a finite number"):
            whole_below(value)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="the value to round up must be a finite number"):
            whole_above(value)  # type: ignore[arg-type]
