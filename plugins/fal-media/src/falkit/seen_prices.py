"""Prices as fal's get_pricing answers them, read out of the answers the Post hook saved.
Every reader here is UNTESTED against a real MCP answer: the rows are those of fal's REST page.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from falkit.models import CURRENCY
from falkit.seen_store import PRICING_TOOL, SeenStore
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

PRICES_KEY = "prices"
# fal names the endpoint alike in a call and in the rows of a pricing answer.
ENDPOINT_FIELD = "endpoint_id"


@dataclass(frozen=True)
class PriceRow:
    """What fal asks for one unit of an endpoint, as the row says it."""

    endpoint: str
    unit_price: float
    unit: str
    currency: str


@dataclass(frozen=True)
class SavedPrice:
    """The newest readable row of an endpoint, with the day the Post hook saw it."""

    row: PriceRow
    day: date
    name: str


def price_rows(body: object) -> list[object] | None:
    """The rows of a pricing answer: its `prices` list, or a bare list; None for any other shape."""
    rows = body.get(PRICES_KEY) if isinstance(body, Mapping) else body
    return list(rows) if isinstance(rows, list) else None


def read_row(raw: object) -> PriceRow | None:
    """A row of a pricing answer; None when a part is missing or of another kind than expected."""
    if not isinstance(raw, Mapping):
        return None
    endpoint, price, unit = raw.get(ENDPOINT_FIELD), raw.get("unit_price"), raw.get("unit")
    currency = raw.get("currency", CURRENCY)
    if not (isinstance(endpoint, str) and endpoint.strip() and isinstance(unit, str)):
        return None
    if not (is_number(price) and price >= 0 and unit.strip() and isinstance(currency, str)):
        return None
    return PriceRow(endpoint, float(price), unit.strip(), currency.strip().upper())


def row_for(body: object, endpoint: str) -> PriceRow | None:
    """The first well-formed row of an answer that is about the endpoint."""
    for raw in price_rows(body) or []:
        row = read_row(raw)
        if row is not None and row.endpoint == endpoint:
            return row
    return None


class SavedPrices:
    """Reads the pricing answers that the Post hook saved; the newest readable row wins."""

    def __init__(self, store: SeenStore) -> None:
        self._store = store

    @classmethod
    def at_default_home(cls) -> SavedPrices:
        return cls(SeenStore.at_default_home())

    def endpoints(self) -> tuple[str, ...]:
        """The endpoints that have any saved pricing answer, sorted."""
        return self._store.endpoints(PRICING_TOOL)

    def latest(self, endpoint: str) -> SavedPrice | None:
        """The price fal last quoted for the endpoint; None when no saved answer has one."""
        for saved in self._store.answers(PRICING_TOOL, endpoint):
            row = row_for(saved.body, endpoint)
            if row is not None:
                return SavedPrice(row, saved.day, saved.name)
            LOG.info("the saved answer %s holds no usable price for %s", saved.name, endpoint)
        return None
