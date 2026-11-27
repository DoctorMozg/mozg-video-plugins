"""The `falkit allow-once` command: records the user's yes to a question the guard could not put."""

from __future__ import annotations

import argparse
import logging
from typing import TextIO

from falkit.config import APPROVAL_TTL_SECONDS
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import words
from falkit.ledger_cli_write import Refusal, write_row
from falkit.ledger_state import APPROVED_TOPIC, UNHEARD_RULE
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def allow_once(session: LedgerSession, call: str, reason: str | None) -> tuple[str, ...]:
    ask = session.state.unheard_ask(call)
    if ask is None:
        raise Refusal(
            f"the ledger has no open {UNHEARD_RULE} refusal for the call {quoted(call)}; only a "
            "question that the guard refused to put can be approved here"
        )
    if ask.approved_at is not None:
        raise Refusal(f"the question of {call} is approved already and not yet used")
    if session.now() - ask.denied_at > APPROVAL_TTL_SECONDS:
        raise Refusal(
            f"the question of {call} was refused over {APPROVAL_TTL_SECONDS / 60:g} minutes ago; "
            "send the call again so that the guard prices it anew"
        )
    session.append("note", topic=APPROVED_TOPIC, call=call, text=reason)
    LOG.info("approved once: %s on %s", call, ask.endpoint)
    return (
        f"approved once: the identical call to {ask.endpoint} may run within "
        f"{APPROVAL_TTL_SECONDS / 60:g} minutes, with the caps still in force",
    )


class AllowOnceCommand:
    name = "allow-once"
    summary = "record the user's yes to a call that the guard refused because nobody saw the ask"

    def __init__(self, ledger: LedgerFactory = Ledger.at_default_home) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            f"Record that the user approved, in the chat, a call that the guard refused with "
            f"{UNHEARD_RULE}: in auto and bypassPermissions modes the question of a hook reaches "
            "nobody. Run it only after the user answered Approve. The identical call may then run "
            f"once within {APPROVAL_TTL_SECONDS / 60:g} minutes."
        )
        parser.add_argument("call", help="the tool_use_id that the refusal named")
        parser.add_argument(
            "--reason", type=words, help="what the user was shown; kept in the ledger"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        return write_row(
            self._ledger(), lambda session: allow_once(session, args.call, args.reason), out, err
        )
