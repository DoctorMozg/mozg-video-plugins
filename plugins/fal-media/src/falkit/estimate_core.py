"""What every price rule shares: the quote, a reader of request fields, number formats."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from falkit.models import Fact, UnpricedError
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

# A count above this is a mistake, and a product with it must stay a finite float.
MAX_COUNT = 1_000_000
# Digits kept after the decimal point: a fraction of a cent shows, float noise does not.
PRECISION = 6


class UnpriceableInputError(UnpricedError):
    """A field of the request holds a value that no price rule can turn into money."""


@dataclass(frozen=True)
class Quote:
    """What a rule makes of one request: the price, the working, the rows it read, what to ask."""

    expected_usd: float
    lines: tuple[str, ...]
    facts: tuple[Fact, ...]
    asks: tuple[str, ...]


class PriceRule(Protocol):
    def quote(self, payload: Mapping[str, object]) -> Quote:
        """Prices one request input; raises UnpriceableInputError for a value it cannot price."""


class ReferenceLengths(Protocol):
    """What is known about the length of a reference video before a request is sent."""

    def seconds_of(self, url: str) -> float | None:
        """The seconds measured for the video behind this address; None when it is not known."""


class NoLengths:
    """Nothing is known about any video, so each reference video counts at the vendor's limit."""

    def seconds_of(self, url: str) -> float | None:
        return None


class KnownLengths:
    """Lengths that a caller measured itself, by the text of the address the request carries."""

    def __init__(self, known: Mapping[str, float]) -> None:
        self._known = dict(known)

    def seconds_of(self, url: str) -> float | None:
        return self._known.get(url)


def measured_seconds(lengths: ReferenceLengths, url: str, what: str) -> float | None:
    """The length known for the video behind `url`; None when unknown or no length to price by."""
    seconds = lengths.seconds_of(url)
    if seconds is None:
        return None
    # A length that is no positive number cannot be trusted to lower a price.
    if not is_number(seconds) or seconds <= 0:
        LOG.warning("a length of %s s is no length of a %s", quoted(seconds), what)
        return None
    return seconds


class QuoteBuilder:
    """Collects the lines, data rows and questions a rule meets while it reads a request."""

    def __init__(self) -> None:
        self._lines: list[str] = []
        self._facts: dict[str, Fact] = {}
        self._asks: list[str] = []

    def line(self, text: str) -> None:
        self._lines.append(text)

    def use(self, *facts: Fact) -> None:
        for fact in facts:
            self._facts[fact.id] = fact

    def ask(self, reason: str) -> None:
        self._asks.append(reason)

    def build(self, expected_usd: float) -> Quote:
        return Quote(
            expected_usd, tuple(self._lines), tuple(self._facts.values()), tuple(self._asks)
        )


class Fields:
    """The fields of one request as a rule reads them: null is absent, a wrong type is no price."""

    def __init__(self, payload: Mapping[str, object]) -> None:
        self._payload = payload

    def value(self, key: str) -> object | None:
        return self._payload.get(key)

    def text(self, key: str) -> str | None:
        found = self._payload.get(key)
        if found is None or isinstance(found, str):
            return found
        raise self._wrong(key, "a text", found)

    def flag(self, key: str) -> bool:
        found = self._payload.get(key)
        if found is None or isinstance(found, bool):
            return bool(found)
        raise self._wrong(key, "true or false", found)

    def count(self, key: str, word: str | None = None) -> int | None:
        """A whole number from 1, given as a number or as digits; absent, or `word`, is None."""
        found = self._payload.get(key)
        if found is None or found == word:
            return None
        number = self._whole(found)
        if number is None or not 1 <= number <= MAX_COUNT:
            raise self._wrong(key, f"a whole number from 1 to {MAX_COUNT}", found)
        return number

    def number(self, key: str) -> float | None:
        """A finite number that is not below 0; absent is None."""
        found = self._payload.get(key)
        if found is None:
            return None
        if not is_number(found) or found < 0:
            raise self._wrong(key, "a number of 0 or more", found)
        return float(found)

    def items(self, key: str) -> list[object]:
        found = self._payload.get(key)
        if found is None:
            return []
        if not isinstance(found, list):
            raise self._wrong(key, "a list", found)
        return found

    @staticmethod
    def _whole(found: object) -> int | None:
        if is_whole(found):
            return found
        if isinstance(found, str) and found.isascii() and found.isdecimal():
            try:
                return int(found)
            except ValueError:
                # Python refuses to convert a very long digit string, which is no count anyway.
                return None
        return None

    @staticmethod
    def _wrong(key: str, wanted: str, found: object) -> UnpriceableInputError:
        return UnpriceableInputError(f"{key} must be {wanted}, got {quoted(found)}")


def usd(amount: float) -> str:
    """Dollars with the cents always shown and the digits below a cent kept: $0.80, $0.00512."""
    whole, _, cents = f"{amount:.{PRECISION}f}".rstrip("0").partition(".")
    return f"${whole}.{cents.ljust(2, '0')}"


def plain(number: float) -> str:
    """A number without a trailing `.0`: 4 or 34.2."""
    return f"{number:.{PRECISION}f}".rstrip("0").rstrip(".")
