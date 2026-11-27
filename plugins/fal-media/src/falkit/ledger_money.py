"""What the calls of the ledger cost, what is left of the budget, and when to ask or refuse."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from falkit.estimate_core import PRECISION
from falkit.ledger_entry import Budget, Entry
from falkit.ledger_state import LedgerState
from falkit.validate import require_non_negative

DayOf = Callable[[float], str]


def local_day(seconds: float) -> str:
    """The calendar day of a moment in the local time zone, as YYYY-MM-DD."""
    return datetime.fromtimestamp(seconds).date().isoformat()


def known_charge(entry: Entry) -> float | None:
    """The charge once it is firm: set by a person, measured, or nil for a call turned away."""
    if entry.settled_usd is not None:
        return entry.settled_usd
    if entry.failed_free:
        return 0.0
    if entry.state == "verified":
        return entry.verified_usd
    return None


def charge_of(entry: Entry) -> float:
    """Dollars to count for a call: the firm charge, else the worst case that was reserved."""
    known = known_charge(entry)
    return entry.usd_reserved if known is None else known


@dataclass(frozen=True)
class Totals:
    """Money of a set of calls: `held` is only a worst case yet, `charged` is firm."""

    held_usd: float = 0.0
    charged_usd: float = 0.0

    @property
    def usd(self) -> float:
        return round(self.held_usd + self.charged_usd, PRECISION)


@dataclass(frozen=True)
class Spend:
    """The money of the budget window as a whole, and of today inside it."""

    window: Totals
    today: Totals


def totals_of(entries: Iterable[Entry]) -> Totals:
    """Dollars held as a worst case and dollars charged for good, by the ledger's own rule."""
    held: list[float] = []
    charged: list[float] = []
    for entry in entries:
        (held if known_charge(entry) is None else charged).append(charge_of(entry))
    return Totals(_total(held), _total(charged))


def in_window(state: LedgerState, day_of: DayOf) -> list[tuple[str, Entry]]:
    """Each call inside the budget window, with its day; no budget means every call."""
    since = state.budget.since if state.budget is not None else None
    dated = [(day_of(entry.started_at), entry) for entry in state.entries.values()]
    return [(day, entry) for day, entry in dated if since is None or day >= since]


def _spend(dated: list[tuple[str, Entry]], today: str) -> Spend:
    return Spend(
        window=totals_of(entry for _, entry in dated),
        today=totals_of(entry for day, entry in dated if day == today),
    )


def spend_of(state: LedgerState, today: str, day_of: DayOf) -> Spend:
    """Adds up the calls that fall inside the budget window; no budget means all calls."""
    return _spend(in_window(state, day_of), today)


def made_in(folder: Path) -> Callable[[Entry], bool]:
    """Whether a call's session worked in the folder or one inside it, by the folder it recorded."""
    if not isinstance(folder, Path) or not folder.is_absolute():
        raise ValueError(f"folder must be an absolute Path, got {folder!r}")
    # A link to the project and the project itself are one place, so both spellings count.
    bases = {Path(os.path.normpath(folder)), Path(os.path.realpath(folder))}

    def test(entry: Entry) -> bool:
        if entry.cwd is None:
            return False
        where = Path(os.path.normpath(entry.cwd))
        return any(where.is_relative_to(base) for base in bases)

    return test


@dataclass(frozen=True)
class FolderSpend:
    """The money of the calls made in one folder, and of the rest of the budget window."""

    folder: Path
    inside: Spend
    calls: int
    outside: Totals
    outside_calls: int
    # Calls that recorded no folder, from hooks that did not send one; counted outside.
    unplaced: int


def folder_spend(state: LedgerState, today: str, day_of: DayOf, folder: Path) -> FolderSpend:
    """Splits the window's calls by the folder their session worked in."""
    here = made_in(folder)
    dated = in_window(state, day_of)
    inside = [(day, entry) for day, entry in dated if here(entry)]
    outside = [entry for _, entry in dated if not here(entry)]
    return FolderSpend(
        folder=folder,
        inside=_spend(inside, today),
        calls=len(inside),
        outside=totals_of(outside),
        outside_calls=len(outside),
        unplaced=sum(1 for entry in outside if entry.cwd is None),
    )


@dataclass(frozen=True)
class SeriesTie:
    """The calls that the plans given take, each with the series of the plan that takes it."""

    series_id: str
    # The plans given that make an episode of this series, in the order they were given.
    plan_ids: tuple[str, ...]
    series_of: Mapping[str, str | None]

    def takes(self, entry: Entry) -> bool:
        return self.series_of.get(entry.tool_use_id) == self.series_id


@dataclass(frozen=True)
class SeriesSpend:
    """The money of the calls of one series, and of the rest of the budget window."""

    tie: SeriesTie
    inside: Spend
    calls: int
    outside: Totals
    outside_calls: int
    # Calls that no plan given takes, such as one whose input was changed; counted outside.
    untied: int


def series_spend(state: LedgerState, today: str, day_of: DayOf, tie: SeriesTie) -> SeriesSpend:
    """Splits the window's calls by the series of the plan that takes each."""
    dated = in_window(state, day_of)
    inside = [(day, entry) for day, entry in dated if tie.takes(entry)]
    outside = [entry for _, entry in dated if not tie.takes(entry)]
    return SeriesSpend(
        tie=tie,
        inside=_spend(inside, today),
        calls=len(inside),
        outside=totals_of(outside),
        outside_calls=len(outside),
        untied=sum(1 for entry in outside if entry.tool_use_id not in tie.series_of),
    )


def _total(amounts: list[float]) -> float:
    # The start value keeps an empty sum a float, as the fields of Totals say.
    return round(sum(amounts, 0.0), PRECISION)


@dataclass(frozen=True)
class CapOverrun:
    """A call that would take the spend past a cap, with the numbers for the message."""

    cap: Literal["total", "daily"]
    limit_usd: float
    spent: Totals
    cost_usd: float

    @property
    def would_be_usd(self) -> float:
        return round(self.spent.usd + self.cost_usd, PRECISION)


def find_overrun(budget: Budget, spend: Spend, cost_usd: float) -> CapOverrun | None:
    """The cap that a call of this cost would break, the total one first; None when it fits."""
    cost = require_non_negative(cost_usd, "cost_usd")
    if round(spend.window.usd + cost, PRECISION) > budget.total_usd:
        return CapOverrun("total", budget.total_usd, spend.window, cost)
    if budget.daily_usd is not None and round(spend.today.usd + cost, PRECISION) > budget.daily_usd:
        return CapOverrun("daily", budget.daily_usd, spend.today, cost)
    return None


def remaining_usd(budget: Budget, spend: Spend) -> float:
    """What may still be spent: the smaller of what the total and the daily cap leave."""
    left = budget.total_usd - spend.window.usd
    if budget.daily_usd is not None:
        left = min(left, budget.daily_usd - spend.today.usd)
    return round(left, PRECISION)


@dataclass(frozen=True)
class Confirmation:
    """Why a call that fits the budget still needs a yes from the person."""

    reason: Literal["threshold", "share"]
    limit_usd: float
    remaining_usd: float


def needs_confirmation(budget: Budget, spend: Spend, cost_usd: float) -> Confirmation | None:
    """A call asks first when it costs the set amount or more, or over half of what remains."""
    cost = require_non_negative(cost_usd, "cost_usd")
    remaining = remaining_usd(budget, spend)
    if cost >= budget.confirm_above_usd:
        return Confirmation("threshold", budget.confirm_above_usd, remaining)
    if cost > remaining / 2:
        return Confirmation("share", remaining / 2, remaining)
    return None
