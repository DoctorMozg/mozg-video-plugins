"""One locked write for the commands that change the ledger, and the refusals they share."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.errors import FalError
from falkit.ledger import Ledger, LedgerSession
from falkit.ledger_entry import Entry
from falkit.ledger_report_guard import damage_summary, outlook_of, outlook_text
from falkit.ledger_state import LedgerState
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# Does its own checks, adds exactly one row, and returns the lines that say what it did.
Mutation = Callable[[LedgerSession], Sequence[str]]


class Refusal(FalError):
    """The ledger does not allow what was asked; nothing was written."""


def require_intact(state: LedgerState) -> None:
    """A damaged line may hide the row a decision rests on, so no row is added beside it."""
    if state.damaged:
        raise Refusal(
            f"{damage_summary(state)}, so nothing was written. falkit never repairs the ledger, "
            "and the guard denies billable calls until it is checked: run `falkit doctor`"
        )


def require_call(state: LedgerState, call: str) -> Entry:
    """The call by either of its ids, as `fetch` reads them."""
    found = state.find(call)
    if found is None:
        raise Refusal(f"the ledger has no call with the id {quoted(call)}")
    return found


def write_row(ledger: Ledger, mutation: Mutation, out: TextIO, err: TextIO) -> int:
    """Runs the mutation under the ledger lock, then says what changed and what the guard allows."""
    try:
        with ledger.locked() as session:
            require_intact(session.state)
            lines = mutation(session)
            outlook = outlook_of(session.state, session.spend())
    except Refusal as error:
        LOG.warning("refused: %s", error)
        return refuse(PROG, err, error, EXIT_REFUSED)
    out.write("".join(f"{line}\n" for line in (*lines, outlook_text(outlook))))
    return EXIT_OK
