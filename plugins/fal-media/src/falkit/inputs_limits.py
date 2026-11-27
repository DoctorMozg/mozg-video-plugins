"""The limits of JSON Schema that bound a number, a text or a list, and how messages word them."""

from __future__ import annotations

import operator
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from falkit.inputs_values import shown
from falkit.validate import is_number

Bounds = Literal["value", "length", "items"]


@dataclass(frozen=True)
class Limit:
    """One limit keyword: what it bounds, how a message and the table word it, when it is broken."""

    keyword: str
    bounds: Bounds
    phrase: str
    symbol: str
    broken: Callable[[float, float], bool]


LIMITS = (
    Limit("minimum", "value", "at least", ">=", operator.lt),
    Limit("maximum", "value", "at most", "<=", operator.gt),
    Limit("exclusiveMinimum", "value", "above", ">", operator.le),
    Limit("exclusiveMaximum", "value", "below", "<", operator.ge),
    Limit("minLength", "length", "at least", ">=", operator.lt),
    Limit("maxLength", "length", "at most", "<=", operator.gt),
    Limit("minItems", "items", "at least", ">=", operator.lt),
    Limit("maxItems", "items", "at most", "<=", operator.gt),
)
LIMIT_KEYWORDS = tuple(limit.keyword for limit in LIMITS)
_TABLE_PREFIX = {"value": "", "length": "length ", "items": "items "}
_NOUNS = {"length": "character", "items": "item"}


def _measure(value: object) -> tuple[Bounds, float] | None:
    # A bool, null, NaN and an object have no size that these keywords bound.
    if isinstance(value, str):
        return "length", len(value)
    if isinstance(value, list | tuple):
        return "items", len(value)
    return ("value", value) if is_number(value) else None


def _message(limit: Limit, bound: float, amount: float, value: object) -> str:
    if limit.bounds == "value":
        return f"must be {limit.phrase} {shown(bound)}, got {shown(value)}"
    plural = "" if bound == 1 else "s"
    return f"must have {limit.phrase} {shown(bound)} {_NOUNS[limit.bounds]}{plural}, got {amount}"


def limit_problems(shape: Mapping[str, object], value: object) -> list[str]:
    """What the limit keywords of one shape say against a value, one message each."""
    measured = _measure(value)
    if measured is None:
        return []
    bounds, amount = measured
    found: list[str] = []
    for limit in LIMITS:
        bound = shape.get(limit.keyword)
        if limit.bounds == bounds and is_number(bound) and limit.broken(amount, bound):
            found.append(_message(limit, bound, amount, value))
    return found


def limit_text(limit: Limit, bound: float) -> str:
    """`>= 3000`, `length <= 50000`, `items <= 16`: a limit as the schema table shows it."""
    return f"{_TABLE_PREFIX[limit.bounds]}{limit.symbol} {shown(bound)}"
