"""The `sent` row: the exact input of a billable call, written when the guard lets it through."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from falkit.billable_request import BillableRequest
from falkit.journal_rows import Head
from falkit.journal_scrub import scrub
from falkit.journal_store import Journal


@dataclass(frozen=True)
class Held:
    """A request the guard reserved money for, whether it was allowed or put to the person."""

    call_id: str
    tool: str
    request: BillableRequest
    # A question can be declined, in which case the call never runs; the row says it was asked.
    asked: bool = False


class SentSink(Protocol):
    """Where the guard hands a request that goes out; it may raise, and the guard goes on."""

    def record(self, held: Held) -> None: ...


class JournalSent:
    """Writes the `sent` row of a request to the journal."""

    def __init__(self, journal: Journal) -> None:
        self._journal = journal

    def record(self, held: Held) -> None:
        fields: dict[str, object] = {
            "tool": held.tool,
            "input": scrub(held.request.payload),
            "input_sha256": held.request.input_sha256,
        }
        if held.asked:
            fields["asked"] = True
        self._journal.add("sent", Head(held.call_id, held.request.endpoint), fields)
