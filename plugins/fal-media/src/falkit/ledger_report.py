"""How the ledger commands write a moment of the ledger for a person and for a document."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from falkit.estimate_core import PRECISION, usd
from falkit.estimate_render import JsonObject
from falkit.ledger_entry import Entry
from falkit.ledger_money import DayOf, charge_of, known_charge
from falkit.ledger_money import totals_of as money_of
from falkit.moments import ledger_time
from falkit.text import clipped, one_line

_REASON_CHARS = 100


@dataclass(frozen=True)
class CallFilter:
    """Which calls a listing keeps: those in one state, and those that began on a day or later."""

    state: str | None = None
    since: str | None = None

    def keeps(self, entry: Entry, day_of: DayOf) -> bool:
        if self.state is not None and entry.state != self.state:
            return False
        return self.since is None or day_of(entry.started_at) >= self.since


def _counted(entry: Entry) -> str:
    firm = known_charge(entry)
    if firm is None:
        return f"held {usd(entry.usd_reserved)}"
    return f"charged {usd(firm)}"


def _times(entry: Entry) -> str:
    started = ledger_time(entry.started_at)
    if entry.ended_at is None:
        return f"from {started}, open"
    return f"from {started} to {ledger_time(entry.ended_at)}"


def _release_reason(entry: Entry) -> str | None:
    """Why a person or the end of a session freed the hold: a released call alone has one."""
    return entry.reason if entry.state == "released" else None


def call_line(entry: Entry) -> str:
    """One call in one line: what it is, what it holds or cost, and when it ran."""
    parts = [
        one_line(entry.tool_use_id),
        entry.state,
        one_line(entry.endpoint),
        f"reserved {usd(entry.usd_reserved)}",
        _counted(entry),
        _times(entry),
    ]
    if entry.request_id is not None:
        parts.append(f"request {one_line(entry.request_id)}")
    released = _release_reason(entry)
    if released is not None:
        parts.append(f"reason {clipped(released, _REASON_CHARS)}")
    if entry.flagged_sentence is not None:
        parts.append(entry.flagged_sentence)
    return "  ".join(parts)


def call_document(entry: Entry) -> JsonObject:
    return {
        "tool_use_id": entry.tool_use_id,
        "state": entry.state,
        "endpoint": entry.endpoint,
        "usd_reserved": entry.usd_reserved,
        "usd_charged": known_charge(entry),
        "usd_counted": charge_of(entry),
        "started_at": ledger_time(entry.started_at),
        "ended_at": None if entry.ended_at is None else ledger_time(entry.ended_at),
        "request_id": entry.request_id,
        "marker": entry.marker,
        "release_reason": _release_reason(entry),
    }


@dataclass(frozen=True)
class ShownTotals:
    """The calls a listing shows, out of all the calls the ledger holds, and their money."""

    shown: int
    of: int
    reserved_usd: float
    charged_usd: float
    held_usd: float


def totals_of(shown: Sequence[Entry], of: int) -> ShownTotals:
    money = money_of(shown)
    return ShownTotals(
        shown=len(shown),
        of=of,
        reserved_usd=round(sum((entry.usd_reserved for entry in shown), 0.0), PRECISION),
        charged_usd=money.charged_usd,
        held_usd=money.held_usd,
    )


def totals_line(totals: ShownTotals) -> str:
    return (
        f"{totals.shown} of {totals.of} call(s) shown: reserved {usd(totals.reserved_usd)}, "
        f"charged {usd(totals.charged_usd)}, held {usd(totals.held_usd)}"
    )


def totals_document(totals: ShownTotals) -> JsonObject:
    return {
        "shown": totals.shown,
        "of": totals.of,
        "reserved_usd": totals.reserved_usd,
        "charged_usd": totals.charged_usd,
        "held_usd": totals.held_usd,
    }


def listing_text(shown: Sequence[Entry], of: int) -> str:
    lines = [call_line(entry) for entry in shown] or ["no call matches"]
    return "".join(f"{line}\n" for line in (*lines, totals_line(totals_of(shown, of))))


def listing_document(shown: Sequence[Entry], of: int) -> JsonObject:
    return {
        "calls": [call_document(entry) for entry in shown],
        "totals": totals_document(totals_of(shown, of)),
    }
