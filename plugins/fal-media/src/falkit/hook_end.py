"""The SessionEnd engine: frees the holds of questions that the session never saw answered."""

from __future__ import annotations

import logging

from falkit.hook_io import SessionEnd
from falkit.ledger import Ledger
from falkit.ledger_entry import Entry
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

_WHY_CHARS = 40


def release_reason(ending: SessionEnd) -> str:
    """The words of the `released` row: that the session ended, how, and why the hold is free."""
    how = "" if ending.reason is None else f" ({clipped(ending.reason, _WHY_CHARS)})"
    return f"released at session end{how}: the question put to the person got no answer"


def _is_open_question_of(entry: Entry, session_id: str) -> bool:
    # A figure that a person settled (`--billed`, `settle`) is a decision, and it stands.
    return entry.session == session_id and entry.unanswered_ask and entry.settled_usd is None


class SessionReleaser:
    """Frees every hold that a session put to the person and never saw answered."""

    def __init__(self, ledger: Ledger) -> None:
        self._ledger = ledger

    def release(self, ending: SessionEnd) -> tuple[str, ...]:
        """Writes one `released` row for each such hold and returns their call ids."""
        if not isinstance(ending, SessionEnd):
            raise ValueError(f"ending must be a SessionEnd, got {quoted(ending)}")
        if not self._ledger.may_name_session(ending.session_id):
            # Most sessions never touch fal, and an ended one wrote all its rows before this read,
            # so ending it costs no lock, no replay and no data folder.
            return ()
        with self._ledger.locked() as session:
            if session.state.damaged or session.state.torn_tail is not None:
                # A write beside a cut-off row would turn it into a bad line, and the guard
                # then denies every billable call; ending a session must not do that.
                LOG.warning(
                    "the ledger is damaged or cut off, so no hold of the ended session is freed"
                )
                return ()
            held = [
                entry
                for entry in session.state.entries.values()
                if _is_open_question_of(entry, ending.session_id)
            ]
            reason = release_reason(ending)
            for entry in held:
                session.append(
                    "released", tool_use_id=entry.tool_use_id, reason=reason, at_session_end=True
                )
                LOG.info("freed the hold of %s (%s)", entry.tool_use_id, entry.endpoint)
        return tuple(entry.tool_use_id for entry in held)
