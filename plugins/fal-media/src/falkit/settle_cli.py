"""The `falkit settle` command: a figure read off the fal dashboard becomes the call's charge."""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from typing import TextIO

from falkit.estimate_core import usd
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import call_id, usd_amount, words
from falkit.ledger_cli_write import require_call, write_row
from falkit.ledger_entry import Entry
from falkit.ledger_money import charge_of, known_charge

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settlement:
    """A call and the dollars the person says it cost."""

    call: str
    usd: float
    reason: str | None = None


def _basis(entry: Entry) -> str:
    """What the figure that counted until now stood on."""
    if entry.released_unchecked:
        return "a guess made when its session ended"
    return "a firm charge" if known_charge(entry) is not None else "a worst case"


def settle_call(session: LedgerSession, settlement: Settlement) -> tuple[str, ...]:
    entry = require_call(session.state, settlement.call)
    counted = charge_of(entry)
    session.append(
        "settled", tool_use_id=entry.tool_use_id, usd=settlement.usd, reason=settlement.reason
    )
    LOG.info("settled %s at %s, counted at %s before", entry.tool_use_id, settlement.usd, counted)
    lines = [
        f"settled {entry.tool_use_id} ({entry.endpoint}) at {usd(settlement.usd)}; "
        f"it was counted at {usd(counted)} as {_basis(entry)}, state {entry.state}"
    ]
    if settlement.usd > entry.usd_reserved:
        lines.append(
            f"note: {usd(settlement.usd)} is above the {usd(entry.usd_reserved)} that was "
            "reserved, and the caps count the figure given"
        )
    if entry.in_flight:
        lines.append(
            f"note: the call is still {entry.state}; the figure stays even if an answer arrives"
        )
    return tuple(lines)


class SettleCommand:
    name = "settle"
    summary = "set what a call really cost, from the fal dashboard, in the ledger"

    def __init__(self, ledger: LedgerFactory = Ledger.at_default_home) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Write the cost of one call as read off the fal dashboard. The figure replaces the "
            "worst case the caps hold for it and wins over any later answer. The call is named "
            "by its tool_use_id or its request id."
        )
        parser.add_argument("call", type=call_id, help="tool_use_id or request id of the call")
        parser.add_argument(
            "--usd", required=True, type=usd_amount, help="what the call cost, in dollars"
        )
        parser.add_argument(
            "--reason", type=words, help="where the figure comes from; kept beside it"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        settlement = Settlement(args.call, args.usd, args.reason)
        return write_row(self._ledger(), lambda session: settle_call(session, settlement), out, err)
