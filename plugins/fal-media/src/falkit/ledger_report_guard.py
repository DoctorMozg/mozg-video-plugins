"""What the guard will do with the next billable call, and the damage a ledger can carry."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.config import BREAKER_STRIKES
from falkit.estimate_core import PRECISION, usd
from falkit.estimate_render import JsonObject
from falkit.hook_errors import redacted
from falkit.ledger_entry import Budget, DamagedLine
from falkit.ledger_events import release_of
from falkit.ledger_money import Spend, remaining_usd
from falkit.ledger_state import LedgerState

# A ledger can hold many bad lines; the line numbers shown stop here and the rest are counted.
MAX_LINES_NAMED = 5
# Such a row is sound; editing or removing it would lose what another session recorded.
UPGRADE = "upgrade fal-media and leave those lines as they are"


@dataclass(frozen=True)
class Closed:
    """Every billable call is denied, for these reasons."""

    blockers: tuple[str, ...]


@dataclass(frozen=True)
class Open:
    """Billable calls go on: one may cost up to `remaining_usd`, and asks first from the other."""

    remaining_usd: float
    confirm_above_usd: float


Outlook = Closed | Open


def _used_up(budget: Budget, spend: Spend) -> list[str]:
    found: list[str] = []
    if round(budget.total_usd - spend.window.usd, PRECISION) <= 0:
        found.append(f"the total cap of {usd(budget.total_usd)} is used up")
    daily = budget.daily_usd
    if daily is not None and round(daily - spend.today.usd, PRECISION) <= 0:
        found.append(f"today's daily cap of {usd(daily)} is used up")
    return found


def _blockers(state: LedgerState, spend: Spend) -> list[str]:
    """The reasons in the order the guard looks for them."""
    found: list[str] = []
    if state.damaged:
        found.append(f"the ledger has {len(state.damaged)} damaged line(s)")
    if state.budget is None:
        found.append("no budget is set")
    if state.breaker_tripped:
        found.append(f"the breaker is open after {BREAKER_STRIKES} failures in a row")
    if state.budget is not None:
        found += _used_up(state.budget, spend)
    return found


def outlook_of(state: LedgerState, spend: Spend) -> Outlook:
    """What the Pre hook would do with a billable call now, from the same state and spend."""
    blockers = _blockers(state, spend)
    budget = state.budget
    if blockers or budget is None:
        return Closed(tuple(blockers))
    return Open(remaining_usd(budget, spend), budget.confirm_above_usd)


def outlook_text(outlook: Outlook) -> str:
    if isinstance(outlook, Closed):
        return f"guard: every billable call is denied: {'; '.join(outlook.blockers)}"
    return (
        f"guard: billable calls go on; up to {usd(outlook.remaining_usd)} can still be reserved, "
        f"and a call of {usd(outlook.confirm_above_usd)} or more, or over half of what is left, "
        "asks first"
    )


def outlook_document(outlook: Outlook) -> JsonObject:
    if isinstance(outlook, Closed):
        return {"open": False, "blockers": list(outlook.blockers)}
    return {
        "open": True,
        "remaining_usd": outlook.remaining_usd,
        "confirm_above_usd": outlook.confirm_above_usd,
    }


def _named(lines: list[DamagedLine]) -> str:
    shown = ", ".join(str(item.line_number) for item in lines[:MAX_LINES_NAMED])
    more = len(lines) - MAX_LINES_NAMED
    label = "line" if len(lines) == 1 else "lines"
    return f"{label} {shown}" + (f" and {more} more" if more > 0 else "")


def damage_summary(state: LedgerState) -> str | None:
    """What is wrong with the file in one line, or None where nothing is."""
    found: list[str] = []
    if state.damaged:
        found.append(f"{len(state.damaged)} damaged line(s) ({_named(state.damaged)})")
    if state.torn_tail is not None:
        found.append(f"a cut-off last row (line {state.torn_tail.line_number})")
    if not found:
        return None
    newest = newest_writer(state.damaged)
    upgrade = (
        "" if newest is None else f"; falkit {newest} wrote rows this one cannot read: {UPGRADE}"
    )
    return f"the ledger has {' and '.join(found)}{upgrade}"


def newest_writer(lines: Sequence[DamagedLine]) -> str | None:
    """The latest falkit that wrote any of these lines, when an upgrade would read them."""
    named = [line.newer_writer for line in lines if line.newer_writer is not None]
    return max(named, key=lambda version: release_of(version) or (0, 0, 0)) if named else None


def damage_notice(state: LedgerState) -> str | None:
    """The line a command that only reads prints on stderr when it could not read it all."""
    summary = damage_summary(state)
    if summary is None:
        return None
    return (
        f"{summary}, so what is shown may be incomplete. "
        "falkit never repairs the ledger: run `falkit doctor`"
    )


def _line_document(line: DamagedLine) -> JsonObject:
    return {
        "line": line.line_number,
        "bytes": line.length,
        "sha256": line.sha256,
        "reason": redacted(line.reason),
    }


def damage_document(state: LedgerState) -> JsonObject:
    torn = state.torn_tail
    return {
        "damaged_lines": [_line_document(line) for line in state.damaged],
        "cut_off_row": None if torn is None else _line_document(torn),
    }


def damage_status(state: LedgerState) -> int:
    """A command that only reads ends with an error while any line is damaged."""
    return EXIT_FAILED if state.damaged else EXIT_OK


def report_damage(state: LedgerState, err: TextIO) -> int:
    """Says on `err` what is wrong with the file, if anything, and gives the exit status for it."""
    notice = damage_notice(state)
    if notice is not None:
        err.write(f"falkit: {notice}\n")
    return damage_status(state)
