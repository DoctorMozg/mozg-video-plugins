"""How `falkit prices` shows what fal quoted: one line for each endpoint, or one JSON document."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from falkit.config import LIVE_PRICE_ASK_PERCENT
from falkit.estimate_core import plain, usd
from falkit.price_compare import Comparison, Difference
from falkit.seen_prices import PriceRow
from falkit.text import clipped

MAX_UNIT_CHARS = 40
MAX_CURRENCY_CHARS = 8
UNREAD = "no saved answer holds a price row that can be read"


@dataclass(frozen=True)
class Listed:
    """An endpoint with saved pricing answers, and the comparison when any holds a price."""

    endpoint: str
    found: Comparison | None

    @property
    def difference(self) -> Difference | None:
        return None if self.found is None else self.found.difference

    @property
    def above(self) -> bool:
        difference = self.difference
        return difference is not None and difference.above


def _quote(row: PriceRow) -> str:
    """The price as fal wrote it, for a row that could not be turned into a rate."""
    unit, currency = clipped(row.unit, MAX_UNIT_CHARS), clipped(row.currency, MAX_CURRENCY_CHARS)
    return f"{plain(row.unit_price)} {currency} per {unit}"


def _compared(difference: Difference, day: str) -> str:
    live, bundled = difference.live, difference.bundled
    gap = round(abs(difference.percent), 2)
    side = "above" if difference.percent > 0 else "below"
    how = f"{plain(gap)}% {side}" if gap else "the same as"
    working = f", counted from {bundled.how}" if bundled.how else ""
    return (
        f"live {usd(live.usd)} per {live.per} is {how} bundled "
        f"{usd(bundled.rate.usd)} per {bundled.rate.per}{working} (seen {day})"
    )


def line_of(item: Listed) -> str:
    found = item.found
    if found is None:
        return f"??     {item.endpoint}: saved, but {UNREAD}"
    day = found.saved.day.isoformat()
    if found.difference is None:
        return (
            f"--     {item.endpoint}: live {_quote(found.saved.row)} (seen {day}); "
            f"not compared: {found.reason}"
        )
    mark = "ABOVE" if item.above else "ok   "
    return f"{mark}  {item.endpoint}: {_compared(found.difference, day)}"


def _compared_count(items: Sequence[Listed]) -> int:
    return sum(1 for item in items if item.difference is not None)


def _verdict(items: Sequence[Listed]) -> str:
    compared, above = _compared_count(items), sum(1 for item in items if item.above)
    limit = plain(LIVE_PRICE_ASK_PERCENT)
    if above:
        return (
            f"Endpoints more than {limit}% above the bundled price: {above} of {compared} compared."
        )
    if compared:
        return f"No compared price is more than {limit}% above the bundled one."
    return "No saved price could be compared with a bundled one."


def prices_text(items: Sequence[Listed]) -> str:
    if not items:
        return (
            "No price that fal quoted is saved yet. The Post hook keeps the answer of every "
            "get_pricing call, so ask for a price first and run this again.\n"
        )
    heading = "Prices that fal quoted, against the bundled data:"
    return "\n".join([heading, *map(line_of, items), "", _verdict(items)]) + "\n"


def _entry(item: Listed) -> dict[str, object]:
    found, difference = item.found, item.difference
    entry: dict[str, object] = {
        "endpoint": item.endpoint,
        "seen": None,
        "quote": None,
        "live": None,
        "bundled": None,
        "percent": None,
        "above": item.above,
        "reason": UNREAD,
    }
    if found is None:
        return entry
    row = found.saved.row
    entry.update(
        seen=found.saved.day.isoformat(),
        quote={"unit_price": row.unit_price, "unit": row.unit, "currency": row.currency},
        reason=found.reason,
    )
    if difference is not None:
        bundled = difference.bundled
        entry.update(
            live={"usd": difference.live.usd, "per": difference.live.per},
            bundled={
                "usd": bundled.rate.usd,
                "per": bundled.rate.per,
                "row": bundled.fact.id,
                "verified_on": bundled.fact.verified_on.isoformat(),
                "how": bundled.how,
            },
            percent=difference.percent,
        )
    return entry


def prices_document(items: Sequence[Listed]) -> dict[str, object]:
    return {
        "threshold_percent": LIVE_PRICE_ASK_PERCENT,
        "compared": _compared_count(items),
        "above": sum(1 for item in items if item.above),
        "prices": [_entry(item) for item in items],
    }
