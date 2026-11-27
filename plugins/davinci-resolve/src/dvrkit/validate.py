"""Checks for the inputs of public functions; each gives the checked value back for use."""

from __future__ import annotations

import math
from fractions import Fraction
from numbers import Integral, Real
from typing import TypeGuard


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


def _past_a_float(value: object) -> bool:
    if isinstance(value, tuple | list):
        return any(_past_a_float(item) for item in value)
    return is_whole(value) and not is_number(value)


def shown(value: object) -> str:
    """`repr` of a refused value; an integer past float range is named, its digits help no one."""
    if not _past_a_float(value):
        return repr(value)
    if isinstance(value, tuple | list):
        # Member by member, so a side of a pair that is fine is still shown as it is.
        inner = ", ".join(shown(item) for item in value)
        if isinstance(value, list):
            return f"[{inner}]"
        return f"({inner},)" if len(value) == 1 else f"({inner})"
    return "an integer beyond the range of a float"


def require_number(value: object, name: str) -> float:
    if not is_number(value):
        raise ValueError(f"{name} must be a finite number, got {shown(value)}")
    return float(value)


def require_positive(value: object, name: str) -> float:
    if not is_number(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number, got {shown(value)}")
    return float(value)


def require_non_negative(value: object, name: str) -> float:
    if not is_number(value) or value < 0:
        raise ValueError(f"{name} must be a number, 0 or more, got {shown(value)}")
    return float(value)


def require_whole(value: object, name: str, least: int = 0) -> int:
    if not is_whole(value) or value < least:
        raise ValueError(f"{name} must be a whole number, {least} or more, got {shown(value)}")
    return int(value)


def require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty text, got {shown(value)}")
    return value


def require_size(value: object, name: str = "size") -> tuple[int, int]:
    """A (width, height) pair of whole numbers of at least 1, each within the range of a float."""
    if not isinstance(value, tuple | list) or len(value) != 2:
        raise ValueError(f"{name} must be (width, height), got {shown(value)}")
    width, height = value
    # A side past a float cannot be measured with, as the strict JSON loader holds too.
    if not all(is_whole(side) and is_number(side) and side >= 1 for side in (width, height)):
        raise ValueError(f"{name} must be two whole numbers of at least 1, got {shown(value)}")
    return int(width), int(height)
