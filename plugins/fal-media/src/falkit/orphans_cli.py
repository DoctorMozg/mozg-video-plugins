"""The `falkit orphans` command: lists the calls no hook answered and decides them one by one."""

from __future__ import annotations

import argparse
import logging
from typing import TextIO

from falkit.config import RESERVATION_TTL_SECONDS
from falkit.estimate_core import usd
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import call_id, words
from falkit.ledger_cli_write import Refusal, require_call, write_row
from falkit.ledger_entry import Entry
from falkit.ledger_report_guard import damage_document, report_damage
from falkit.orphans_report import (
    orphan_rows,
    orphans_document,
    orphans_text,
    released_rows,
)
from falkit.report_json import to_json

LOG = logging.getLogger(__name__)

BILLED_REASON = "confirmed billed (orphan)"


def _undecided_orphan(session: LedgerSession, call: str) -> Entry:
    """The call, if it is an orphan nobody has decided yet; otherwise why it cannot be."""
    entry = require_call(session.state, call)
    orphans = {orphan.tool_use_id for orphan in session.state.orphans(session.now())}
    if entry.tool_use_id not in orphans:
        raise Refusal(
            f"{entry.tool_use_id} is not an orphan: it is {entry.state}, and only a reservation "
            f"that no hook answered within {RESERVATION_TTL_SECONDS:g} s can be decided here. "
            "To set what a call cost, use `falkit settle`"
        )
    if entry.settled_usd is not None:
        raise Refusal(
            f"{entry.tool_use_id} is already decided: its charge is set at "
            f"{usd(entry.settled_usd)}. To change the figure, use `falkit settle`"
        )
    return entry


def release_orphan(session: LedgerSession, call: str, reason: str) -> tuple[str, ...]:
    entry = _undecided_orphan(session, call)
    session.append("released", tool_use_id=entry.tool_use_id, reason=reason)
    LOG.info("released orphan %s (%s): %s", entry.tool_use_id, entry.endpoint, reason)
    return (
        f"released {entry.tool_use_id} ({entry.endpoint}): the {usd(entry.usd_reserved)} it held "
        "is free and it counts for $0.00",
        "an identical call is no longer refused as a duplicate of it",
    )


def confirm_billed(session: LedgerSession, call: str, reason: str | None) -> tuple[str, ...]:
    entry = _undecided_orphan(session, call)
    note = BILLED_REASON if reason is None else f"{BILLED_REASON}: {reason}"
    session.append("settled", tool_use_id=entry.tool_use_id, usd=entry.usd_reserved, reason=note)
    LOG.info("confirmed orphan %s (%s) as billed", entry.tool_use_id, entry.endpoint)
    return (
        f"confirmed {entry.tool_use_id} ({entry.endpoint}) as billed: its charge is set at "
        f"{usd(entry.usd_reserved)}, the worst case it held",
        f"for the exact figure from the dashboard: falkit settle {entry.tool_use_id} --usd X",
        "an identical call now asks first, as for a finished take; to fetch what was paid for, "
        f"record where it is: falkit note {entry.tool_use_id} --output URL",
    )


class OrphansCommand:
    name = "orphans"
    summary = "list the calls no hook answered, then release them or confirm they were billed"

    def __init__(self, ledger: LedgerFactory = Ledger.at_default_home) -> None:
        # Opened when a run needs it, so a wrong option fails before the ledger is touched.
        self._ledger = ledger

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Without options, list the reservations that no hook answered within "
            f"{RESERVATION_TTL_SECONDS:g} s. fal may have accepted such a call and will bill it "
            "if it ran: look it up on the fal dashboard, then release it or confirm it. A call "
            "that was put to the person and declined is listed too, marked asked: it never ran. "
            "Holds that the end of a session freed are listed after them until they are settled."
        )
        decide = parser.add_mutually_exclusive_group()
        decide.add_argument(
            "--release",
            metavar="ID",
            type=call_id,
            help="the call did not run: free the money it holds (needs --reason)",
        )
        decide.add_argument(
            "--billed",
            metavar="ID",
            type=call_id,
            help="the call ran: keep its worst case as the charge",
        )
        parser.add_argument("--reason", type=words, help="what was found on the dashboard")
        parser.add_argument("--json", action="store_true", help="print the list as JSON")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        self._check(args)
        if args.release is not None:
            reason: str = args.reason
            return write_row(
                self._ledger(), lambda s: release_orphan(s, args.release, reason), out, err
            )
        if args.billed is not None:
            return write_row(
                self._ledger(), lambda s: confirm_billed(s, args.billed, args.reason), out, err
            )
        return self._list(args.json, out, err)

    @staticmethod
    def _check(args: argparse.Namespace) -> None:
        deciding = args.release is not None or args.billed is not None
        if args.release is not None and args.reason is None:
            raise ValueError(
                "--release needs --reason: say why the call is believed not to have run"
            )
        if args.reason is not None and not deciding:
            raise ValueError("--reason goes with --release or --billed")
        if args.json and deciding:
            raise ValueError("--json is for the list of orphans, not for --release or --billed")

    def _list(self, as_json: bool, out: TextIO, err: TextIO) -> int:
        with self._ledger().locked() as session:
            state = session.state
            rows = orphan_rows(state, session.now())
            released = released_rows(state)
        if as_json:
            document = {**orphans_document(rows, released), "ledger": damage_document(state)}
            out.write(to_json(document))
        else:
            out.write(orphans_text(rows, released))
        return report_damage(state, err)
