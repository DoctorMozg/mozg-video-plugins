"""Checks for the inputs of public functions; each gives the checked value back for use."""

from __future__ import annotations

import math
import re
from datetime import date
from fractions import Fraction
from numbers import Integral, Real
from typing import TypeGuard

# date.fromisoformat takes more spellings than this since Python 3.11, and data files use one.
_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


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


def _shown(value: object) -> str:
    """`repr` of a refused value; an integer past float range is named, its digits help no one."""
    if is_whole(value) and not is_number(value):
        return "an integer beyond the range of a float"
    return repr(value)


def require_number(value: object, name: str) -> float:
    if not is_number(value):
        raise ValueError(f"{name} must be a finite number, got {_shown(value)}")
    return float(value)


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


def require_date(value: object, name: str) -> date:
    """A calendar day written YYYY-MM-DD, nothing else."""
    if not isinstance(value, str) or not _ISO_DAY.fullmatch(value):
        raise ValueError(f"{name} must be a day written YYYY-MM-DD, got {_shown(value)}")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{name} is not a real calendar day: {_shown(value)}") from None
