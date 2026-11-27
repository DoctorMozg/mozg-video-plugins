"""The `falkit breaker` command: closes the circuit breaker once its cause was checked."""

from __future__ import annotations

import argparse
import logging
from typing import TextIO

from falkit.config import BREAKER_STRIKES
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import words
from falkit.ledger_cli_write import Refusal, write_row

LOG = logging.getLogger(__name__)


def reset_breaker(session: LedgerSession, reason: str | None) -> tuple[str, ...]:
    state = session.state
    if not state.breaker_tripped:
        raise Refusal(
            f"the breaker is closed ({state.breaker_streak} of {BREAKER_STRIKES} failures in a "
            "row), so there is nothing to reset"
        )
    strikes = state.breaker_streak
    session.append("breaker", action="reset", reason=reason)
    LOG.info("breaker reset after %d failures in a row", strikes)
    return (f"breaker reset: {strikes} failures in a row are cleared",)


class BreakerCommand:
    name = "breaker"
    summary = "close the circuit breaker that stops billable calls after repeated failures"

    def __init__(self, ledger: LedgerFactory = Ledger.at_default_home) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="breaker_command", required=True, metavar="action")
        reset = actions.add_parser(
            "reset",
            help="close the breaker, once the sign-in and the account are known to be fine",
            description=(
                f"Close the breaker that opened after {BREAKER_STRIKES} failures in a row of the "
                "kinds that point at the sign-in or the account. Refused while it is closed."
            ),
        )
        reset.add_argument(
            "--reason", type=words, help="what was checked; kept in the ledger beside the reset"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        return write_row(
            self._ledger(), lambda session: reset_breaker(session, args.reason), out, err
        )
