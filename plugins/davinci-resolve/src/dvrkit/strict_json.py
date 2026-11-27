"""JSON read as the standard has it: no repeated key and no NaN or infinity."""

from __future__ import annotations

import json
import math
import sys
from typing import Any, NoReturn

from dvrkit.validate import is_number

# Digits in the largest float; nearly every integer literal is shorter and skips the range test.
_FLOAT_DIGITS = len(str(int(sys.float_info.max)))


class StrictJsonError(ValueError):
    """Text that the stock parser reads but this one refuses."""


class RepeatedKeyError(StrictJsonError):
    """An object names one key twice; the stock parser would keep the last and drop the first."""

    def __init__(self, key: str) -> None:
        super().__init__(f"the key {key!r} appears twice in one object")
        self.key = key


class NonFiniteNumberError(StrictJsonError):
    """NaN, Infinity or a number too large for a float; JSON Schema bounds let all of them by."""

    def __init__(self, literal: str) -> None:
        # Thousands of digits would bury the message, so a long literal is shown by its start.
        shown = literal if len(literal) <= 40 else f"{literal[:12]}... ({len(literal)} characters)"
        super().__init__(f"{shown} is not a finite JSON number")
        self.literal = literal


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise RepeatedKeyError(key)
        found[key] = value
    return found


def _refuse_constant(literal: str) -> NoReturn:
    raise NonFiniteNumberError(literal)


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):
        raise NonFiniteNumberError(literal)
    return value


def _float_sized_int(literal: str) -> int:
    # int() refuses more than 4300 digits with a plain ValueError, so the length is measured first.
    if len(literal) < _FLOAT_DIGITS:
        return int(literal)
    if len(literal.lstrip("-")) <= _FLOAT_DIGITS:
        value = int(literal)
        if is_number(value):
            # is_number narrows the type to float; int() hands back the same int for mypy.
            return int(value)
    raise NonFiniteNumberError(literal)


def loads_strict(text: str) -> object:
    """Parses JSON text; a repeated key, a number no float can hold or absurd nesting is refused."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {type(text).__name__}")
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_keys,
            parse_constant=_refuse_constant,
            parse_float=_finite_float,
            parse_int=_float_sized_int,
        )
    except RecursionError:
        # The stock parser lets this escape, though the text is at fault and not the program.
        raise StrictJsonError("the text is nested too deeply to read") from None
