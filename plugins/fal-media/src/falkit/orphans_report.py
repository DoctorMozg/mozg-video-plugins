"""The orphans of a ledger as rows for a person to decide on, in text and as a document."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from falkit.config import RESERVATION_TTL_SECONDS
from falkit.estimate_core import usd
from falkit.estimate_render import JsonObject
from falkit.ledger_entry import Entry
from falkit.ledger_state import LedgerState
from falkit.moments import ledger_time
from falkit.text import one_line

_HOW_TO_DECIDE = (
    "decide each one on the fal dashboard (request history; the marker is in the stored input, "
    "as end_user_id, or as the seed where the endpoint has none, as on H3 Max):",
    "  falkit orphans --billed ID                 it ran: keep the worst case as its charge",
    "  falkit settle ID --usd X                   it ran: set the exact charge",
    "  falkit orphans --release ID --reason TEXT  it did not run: free the money it holds",
    "  falkit note ID --request-id RID            it ran: record the id the hook could not read",
    "  marker none: the input had neither (a call made outside a plan, or before seeds marked "
    "takes), so find the call by its endpoint, the sent time and the request id only",
    "an identical call is refused while an orphan is undecided; "
    "after --billed it asks first, after --release it runs",
)
_ASKED_HINT = (
    "a row marked asked was put to the person before it was sent; if it was declined it never "
    "ran, and --release frees it; the end of the session that asked frees it too"
)
_RELEASED_HOW = (
    "risk: a call that was approved and still ran at fal when its session ended is undercounted "
    "until it is settled. Look each one up on the fal dashboard:",
    "  falkit settle ID --usd X   it ran: set the exact charge",
    "  falkit settle ID --usd 0   it did not run: takes it off this list",
)


@dataclass(frozen=True)
class OrphanRow:
    """A call to look up on the fal dashboard: when it was sent, how to find it, what it holds."""

    tool_use_id: str
    endpoint: str
    started_at: float
    marker: str | None
    worst_case_usd: float
    settled_usd: float | None
    # The person was asked first, so the call may be one they declined and that never ran.
    asked: bool = False

    @property
    def window_ends_at(self) -> float:
        return self.started_at + RESERVATION_TTL_SECONDS


@dataclass(frozen=True)
class ReleasedRow:
    """A hold that the end of its session freed: asked, never answered, counted as $0.00 since."""

    tool_use_id: str
    endpoint: str
    asked_at: float
    released_at: float
    marker: str | None
    worst_case_usd: float


def _row(entry: Entry) -> OrphanRow:
    return OrphanRow(
        tool_use_id=entry.tool_use_id,
        endpoint=entry.endpoint,
        started_at=entry.started_at,
        marker=entry.marker,
        worst_case_usd=entry.usd_reserved,
        settled_usd=entry.settled_usd,
        asked=entry.asked,
    )


def orphan_rows(state: LedgerState, now: float) -> tuple[OrphanRow, ...]:
    return tuple(_row(entry) for entry in state.orphans(now))


def released_rows(state: LedgerState) -> tuple[ReleasedRow, ...]:
    """The holds freed at the end of a session that no person has looked up since."""
    return tuple(
        ReleasedRow(
            tool_use_id=entry.tool_use_id,
            endpoint=entry.endpoint,
            asked_at=entry.started_at,
            released_at=entry.ended_at,
            marker=entry.marker,
            worst_case_usd=entry.usd_reserved,
        )
        for entry in state.entries.values()
        # The release always sets the end; the second test only tells that to the type checker.
        if entry.released_unchecked and entry.ended_at is not None
    )


def _when(row: OrphanRow) -> str:
    if row.asked:
        return f"asked {ledger_time(row.started_at)}"
    return f"sent {ledger_time(row.started_at)} to {ledger_time(row.window_ends_at)}"


def _line(row: OrphanRow) -> str:
    decided = "not decided" if row.settled_usd is None else f"charge set at {usd(row.settled_usd)}"
    return "  ".join(
        [
            one_line(row.tool_use_id),
            one_line(row.endpoint),
            _when(row),
            f"marker {one_line(row.marker or 'none')}",
            f"worst case {usd(row.worst_case_usd)}",
            decided,
        ]
    )


def _released_line(row: ReleasedRow) -> str:
    return "  ".join(
        [
            one_line(row.tool_use_id),
            one_line(row.endpoint),
            f"asked {ledger_time(row.asked_at)}",
            f"freed {ledger_time(row.released_at)}",
            f"marker {one_line(row.marker or 'none')}",
            f"worst case {usd(row.worst_case_usd)}",
        ]
    )


def _orphan_lines(rows: Sequence[OrphanRow]) -> list[str]:
    if not rows:
        return ["no orphans: every reservation got an answer from the hooks"]
    return [
        f"{len(rows)} orphan(s): reservations that no hook answered within "
        f"{RESERVATION_TTL_SECONDS:g} s; each is counted at its worst case",
        *(_line(row) for row in rows),
        "",
        *_HOW_TO_DECIDE,
        *([_ASKED_HINT] if any(row.asked for row in rows) else []),
    ]


def _released_lines(released: Sequence[ReleasedRow]) -> list[str]:
    if not released:
        return []
    return [
        "",
        f"{len(released)} hold(s) freed when their session ended: the person was asked and no "
        "answer was recorded, so each counts for $0.00 now",
        *(_released_line(row) for row in released),
        "",
        *_RELEASED_HOW,
    ]


def orphans_text(rows: Sequence[OrphanRow], released: Sequence[ReleasedRow] = ()) -> str:
    lines = [*_orphan_lines(rows), *_released_lines(released)]
    return "".join(f"{line}\n" for line in lines)


def _row_document(row: OrphanRow) -> JsonObject:
    return {
        "tool_use_id": row.tool_use_id,
        "endpoint": row.endpoint,
        "started_at": ledger_time(row.started_at),
        "window_ends_at": ledger_time(row.window_ends_at),
        "marker": row.marker,
        "worst_case_usd": row.worst_case_usd,
        "settled_usd": row.settled_usd,
        "asked": row.asked,
    }


def _released_document(row: ReleasedRow) -> JsonObject:
    return {
        "tool_use_id": row.tool_use_id,
        "endpoint": row.endpoint,
        "asked_at": ledger_time(row.asked_at),
        "released_at": ledger_time(row.released_at),
        "marker": row.marker,
        "worst_case_usd": row.worst_case_usd,
    }


def orphans_document(rows: Sequence[OrphanRow], released: Sequence[ReleasedRow] = ()) -> JsonObject:
    return {
        "reservation_ttl_seconds": RESERVATION_TTL_SECONDS,
        "orphans": [_row_document(row) for row in rows],
        "released_at_session_end": [_released_document(row) for row in released],
    }
