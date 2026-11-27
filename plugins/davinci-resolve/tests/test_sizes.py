"""The byte units: binary multiples, each 1024 times the one before."""

from __future__ import annotations

import pytest
from dvrkit.sizes import GIB, KIB, MIB


class TestByteUnits:
    @pytest.mark.parametrize(
        ("unit", "bytes_"),
        [(KIB, 1024), (MIB, 1_048_576), (GIB, 1_073_741_824)],
        ids=["K", "M", "G"],
    )
    def test_a_unit_is_a_power_of_two_in_bytes(self, unit: int, bytes_: int) -> None:
        assert unit == bytes_

    def test_each_unit_is_1024_times_the_one_before(self) -> None:
        assert (MIB // KIB, GIB // MIB) == (1024, 1024)

    @pytest.mark.parametrize("unit", [KIB, MIB, GIB], ids=["K", "M", "G"])
    def test_a_unit_is_a_whole_number_of_bytes(self, unit: int) -> None:
        assert type(unit) is int
