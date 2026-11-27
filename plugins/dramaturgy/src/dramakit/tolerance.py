"""The one tolerance for float noise in seconds and counts, and whole numbers that forgive it."""

from __future__ import annotations

import math

from dramakit.band import Band
from dramakit.validate import require_number

# A millionth of a second: tools write seconds as floats that differ in the last digits, and a
# check that blocks must not fail on that.
EPSILON = 1e-6


def same_second(left: float, right: float) -> bool:
    return abs(left - right) <= EPSILON


def within(band: Band, value: float) -> bool:
    """Whether `value` lies in the band, give or take the tolerance for float noise."""
    return band.low - EPSILON <= value <= band.high + EPSILON


def whole_below(value: float) -> int:
    """The whole number at or below `value`, forgiving a float that landed a hair under one."""
    return math.floor(require_number(value, "the value to round down") + EPSILON)


def whole_above(value: float) -> int:
    """The whole number at or above `value`, forgiving a float that landed a hair over one."""
    return math.ceil(require_number(value, "the value to round up") - EPSILON)
