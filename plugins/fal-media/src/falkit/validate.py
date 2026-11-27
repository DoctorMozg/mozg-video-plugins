"""Checks for the inputs of public functions; each gives the checked value back for use."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from fractions import Fraction
from numbers import Integral, Real
from typing import TypeGuard

_SHA256 = re.compile(r"[0-9a-f]{64}")


def is_number(value: object) -> TypeGuard[float]:
    """A finite real, numpy scalars included; a bool, Fraction, NaN or infinity is no number."""
    # Callers measure in floats, so an exact Fraction is refused rather than rounded; dvrkit,
    # falkit and dramakit hold the same rule.
    if isinstance(value, bool | Fraction) or not isinstance(value, Real):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # An integer too large for a float cannot be measured with.
        return False


def is_whole(value: object) -> TypeGuard[int]:
    """An integer, numpy integers included; a bool is no count."""
    return isinstance(value, Integral) and not isinstance(value, bool)


def is_sha256(value: object) -> TypeGuard[str]:
    """True for 64 lowercase hex digits, the form of every hash the ledger and its contract hold."""
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _shown(value: object) -> str:
    """`repr` of a refused value; an integer past float range is named, its digits help no one."""
    if is_whole(value) and not is_number(value):
        return "an integer beyond the range of a float"
    return repr(value)


def require_positive(value: object, name: str) -> float:
    if not is_number(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number, got {_shown(value)}")
    return float(value)


def require_non_negative(value: object, name: str) -> float:
    if not is_number(value) or value < 0:
        raise ValueError(f"{name} must be a number, 0 or more, got {_shown(value)}")
    return float(value)


def require_whole(value: object, name: str, least: int = 0) -> int:
    if not is_whole(value) or value < least:
        raise ValueError(f"{name} must be a whole number, {least} or more, got {_shown(value)}")
    return int(value)


def require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty text, got {_shown(value)}")
    return value


def require_day(value: object, name: str) -> date:
    # A datetime is a date too, but subtracting it from a date fails, so it is refused up front.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{name} must be a date without a time, got {_shown(value)}")
    return value
