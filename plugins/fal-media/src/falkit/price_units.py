"""A price in a unit that fal and the bundled data share: per 1000 tokens, per minute."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.errors import FalError
from falkit.models import CURRENCY
from falkit.seen_prices import PriceRow
from falkit.text import quoted

TOKENS = "1000 tokens"
MINUTE = "minute"
CHARACTERS = "1000 characters"
IMAGE = "image"
# One generated sound; the model page's own price line reads "per audios".
AUDIO = "audio"

# A word of fal's unit: the unit that rates are kept in, and how much of it one such word is.
_WORDS: Mapping[str, tuple[str, float]] = {
    "token": (TOKENS, 0.001),
    "minute": (MINUTE, 1.0),
    "min": (MINUTE, 1.0),
    "second": (MINUTE, 1 / 60),
    "sec": (MINUTE, 1 / 60),
    "character": (CHARACTERS, 0.001),
    "char": (CHARACTERS, 0.001),
    "image": (IMAGE, 1.0),
    "audio": (AUDIO, 1.0),
}
_SCALES = {"": 1.0, "k": 1_000.0, "m": 1_000_000.0}
# "1000 tokens", "1k tokens", "minutes": an optional count with its scale letter, then the word.
_UNIT = re.compile(r"(?:(?P<count>[0-9]+(?:\.[0-9]+)?)(?P<scale>[km]?)\s+)?(?P<word>[a-z]+)")


class NotComparableError(FalError):
    """Two prices that cannot be set side by side; the message says why."""


@dataclass(frozen=True)
class Rate:
    """A price for one `per`: the unit that two prices must share before they are compared."""

    per: str
    usd: float


def live_rate(row: PriceRow) -> Rate:
    """The price of a pricing row in the unit it shares with the bundled data."""
    if row.currency != CURRENCY:
        raise NotComparableError(f"fal quotes it in {quoted(row.currency)}, not in {CURRENCY}")
    match = _UNIT.fullmatch(" ".join(row.unit.lower().replace(",", "").split()))
    word = _word(match.group("word")) if match else None
    if match is None or word is None:
        raise NotComparableError(f"the unit {quoted(row.unit)} is not one that can be compared")
    per, size = word
    quantity = float(match.group("count") or 1) * _SCALES[match.group("scale") or ""] * size
    if not math.isfinite(quantity) or quantity <= 0:
        raise NotComparableError(f"the unit {quoted(row.unit)} does not count a usable amount")
    return Rate(per, row.unit_price / quantity)


def _word(word: str) -> tuple[str, float] | None:
    """The entry for a word of the unit; no key ends in `s`, so a plural is its singular."""
    return _WORDS.get(word.removesuffix("s"))
