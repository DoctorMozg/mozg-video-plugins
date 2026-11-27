"""Fal's live price against the bundled one: how far apart they are, and what a request costs."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from falkit.config import LIVE_PRICE_ASK_PERCENT
from falkit.estimate import Estimate
from falkit.estimate_core import PRECISION, plain, usd
from falkit.models import Fact, Models
from falkit.price_bundled import BundledRate, bundled_rate
from falkit.price_units import NotComparableError, Rate, live_rate
from falkit.seen_prices import SavedPrice, SavedPrices

LOG = logging.getLogger(__name__)

# Enough digits that float noise never decides a price that sits exactly on the threshold.
PERCENT_DIGITS = 4


@dataclass(frozen=True)
class LiveEstimate:
    """The worst case of a request at the price fal last quoted, and the question if it is dear."""

    worst_case_usd: float
    question: str | None


class LiveEstimator(Protocol):
    """What the Pre hook needs of the live prices: a request priced as fal last quoted, or None."""

    def estimate_at_live(self, estimate: Estimate) -> LiveEstimate | None: ...


@dataclass(frozen=True)
class Difference:
    """Fal's price and the bundled one in the same unit, and how far fal's is above it."""

    live: Rate
    bundled: BundledRate
    percent: float

    @property
    def above(self) -> bool:
        return self.percent > LIVE_PRICE_ASK_PERCENT

    @property
    def differs(self) -> bool:
        """Over the threshold in either direction; only `above` makes the guard ask."""
        return abs(self.percent) > LIVE_PRICE_ASK_PERCENT

    def scaled(self, amount: float) -> float:
        """The dollars of a bundled estimate at fal's price: both prices count one unit."""
        return round(amount * self.live.usd / self.bundled.rate.usd, PRECISION)


@dataclass(frozen=True)
class Comparison:
    """A saved live price set beside the bundled one; `reason` says why there is no difference."""

    endpoint: str
    saved: SavedPrice
    difference: Difference | None
    reason: str = ""


def ask_text(found: Comparison, cost_usd: float) -> str | None:
    """The question for a live price over the bundled one, with both figures and the day."""
    difference = found.difference
    if difference is None or not difference.above:
        return None
    live, bundled = difference.live, difference.bundled
    how = f" ({bundled.how})" if bundled.how else ""
    return (
        f"fal's price, seen {found.saved.day}, is {usd(live.usd)} per {live.per}: "
        f"{plain(round(difference.percent, 2))}% above the bundled "
        f"{usd(bundled.rate.usd)} per {live.per}{how}. "
        f"At that price this call may cost up to {usd(cost_usd)}."
    )


def quoted_text(found: Comparison) -> str:
    """What fal quoted and when, in fal's unit when it could be read."""
    day = found.saved.day.isoformat()
    difference = found.difference
    if difference is None:
        row = found.saved.row
        return (
            f"{plain(row.unit_price)} {row.currency} per {row.unit} on {day} "
            f"(not compared: {found.reason})"
        )
    return f"{usd(difference.live.usd)} per {difference.live.per} on {day}"


def mismatch_text(found: Comparison) -> str | None:
    """A line for a quote far from the bundled price in either direction; None when close."""
    difference = found.difference
    if difference is None or not difference.differs:
        return None
    live, bundled = difference.live, difference.bundled
    side = "above" if difference.percent > 0 else "below"
    how = f" ({bundled.how})" if bundled.how else ""
    read = bundled.fact.verified_on.isoformat()
    return (
        f"fal quoted {usd(live.usd)} per {live.per} on {found.saved.day.isoformat()}: "
        f"{plain(round(abs(difference.percent), 2))}% {side} the bundled "
        f"{usd(bundled.rate.usd)} per {live.per}{how} (read {read}); "
        "check the vendor page."
    )


class LivePrices:
    """Compares the prices that fal last quoted with the bundled data, endpoint by endpoint."""

    def __init__(self, saved: SavedPrices, models: Models) -> None:
        self._saved = saved
        self._models = models
        self._known = frozenset(models.endpoints())

    def compare(self, endpoint: str, used: Iterable[Fact] = ()) -> Comparison | None:
        """None when no price of the endpoint was saved; `used` are the rows an estimate read."""
        saved = self._saved.latest(endpoint)
        if saved is None:
            return None
        try:
            return Comparison(endpoint, saved, self._difference(saved, endpoint, used))
        except NotComparableError as error:
            LOG.info("the live price of %s is not compared: %s", endpoint, error)
            return Comparison(endpoint, saved, None, str(error))

    def estimate_at_live(self, estimate: Estimate) -> LiveEstimate | None:
        """None when no price was saved or it cannot be set against the bundled one."""
        found = self.compare(estimate.endpoint, estimate.facts)
        if found is None or found.difference is None:
            return None
        worst_case = found.difference.scaled(estimate.worst_case_usd)
        question = ask_text(found, worst_case)
        if question is not None:
            LOG.info("the live price of %s is over the bundled one", estimate.endpoint)
        return LiveEstimate(worst_case, question)

    def _difference(self, saved: SavedPrice, endpoint: str, used: Iterable[Fact]) -> Difference:
        if endpoint not in self._known:
            raise NotComparableError("the bundled data has no price rule for this endpoint")
        live = live_rate(saved.row)
        bundled = bundled_rate(self._models.model_for(endpoint), live.per, used)
        verified = bundled.fact.verified_on
        if saved.day < verified:
            raise NotComparableError(
                f"seen {saved.day}, before the bundled row was verified on {verified}"
            )
        if bundled.rate.usd <= 0:
            raise NotComparableError("the bundled price is zero")
        percent = round((live.usd / bundled.rate.usd - 1) * 100, PERCENT_DIGITS)
        return Difference(live, bundled, percent)
