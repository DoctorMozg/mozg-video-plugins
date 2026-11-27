"""The band: a closed range that is checked when it is made and that places numbers in it."""

from __future__ import annotations

import math
from dataclasses import FrozenInstanceError

import pytest
from dramakit.band import Band


class TestMaking:
    def test_it_keeps_its_two_ends_as_floats(self) -> None:
        band = Band(4, 30)

        assert (band.low, band.high, type(band.low), type(band.high)) == (4.0, 30.0, float, float)

    def test_a_single_point_is_a_band(self) -> None:
        assert Band(3, 3).contains(3)

    def test_the_low_end_cannot_pass_the_high_end(self) -> None:
        with pytest.raises(ValueError, match="low end 5 above its high end 4"):
            Band(5, 4)

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, True, "4", None])
    def test_an_end_must_be_a_finite_number(self, bad: object) -> None:
        with pytest.raises(ValueError, match="the low end of a band"):
            Band(bad, 10)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="the high end of a band"):
            Band(1, bad)  # type: ignore[arg-type]

    def test_a_negative_low_end_is_allowed(self) -> None:
        assert Band(-1, 1).contains(0)

    def test_it_cannot_be_changed(self) -> None:
        with pytest.raises(FrozenInstanceError):
            Band(1, 2).low = 0  # type: ignore[misc]

    def test_two_bands_with_the_same_ends_are_equal(self) -> None:
        assert Band(1, 2) == Band(1.0, 2.0)
        assert hash(Band(1, 2)) == hash(Band(1.0, 2.0))


class TestContains:
    @pytest.mark.parametrize(
        ("value", "inside"),
        [
            (3.99, False),
            (4, True),
            (4.01, True),
            (17, True),
            (29.99, True),
            (30, True),
            (30.01, False),
        ],
    )
    def test_both_ends_belong_to_the_band(self, value: float, inside: bool) -> None:
        assert Band(4, 30).contains(value) is inside

    @pytest.mark.parametrize("bad", [math.nan, math.inf, True, "5", None])
    def test_a_value_that_is_no_number_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="the value to place in a band"):
            Band(1, 2).contains(bad)  # type: ignore[arg-type]


class TestScaled:
    def test_both_ends_are_multiplied(self) -> None:
        assert Band(8, 20).scaled(0.5) == Band(4, 10)

    @pytest.mark.parametrize("factor", [0, -1, math.nan, True])
    def test_a_factor_that_is_not_positive_is_refused(self, factor: float) -> None:
        with pytest.raises(ValueError, match="factor of a band"):
            Band(1, 2).scaled(factor)


class TestShown:
    def test_it_is_written_with_a_to(self) -> None:
        assert str(Band(0.5, 30)) == "0.5 to 30"

    def test_the_dict_is_the_form_a_data_file_writes(self) -> None:
        assert Band(4, 30).as_dict() == {"low": 4.0, "high": 30.0}
