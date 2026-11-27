"""The `falkit budget` command: sets the spending caps and shows what is spent against them."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import TextIO

from falkit.budget_report import (
    BudgetView,
    Caps,
    allowance_text,
    caps_text,
    show_document,
    show_text,
    view_of,
)
from falkit.config import DEFAULT_CONFIRM_ABOVE_USD
from falkit.estimate_core import usd
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import day, positive_usd, usd_amount, words
from falkit.ledger_cli_write import Refusal, write_row
from falkit.ledger_entry import Allowance
from falkit.ledger_export import series_of, series_tie
from falkit.ledger_money import FolderSpend, SeriesSpend, SeriesTie, folder_spend, series_spend
from falkit.ledger_report_guard import damage_document, outlook_of, report_damage
from falkit.ledger_state import LedgerState
from falkit.media_links import links_for
from falkit.plan_loader import read_plan
from falkit.plan_model import Plan, id_problem
from falkit.plan_schema import PlanSchemas, SchemasFactory
from falkit.plan_status import status_as_sent
from falkit.report_json import to_json
from falkit.schemas import PinnedSchemas
from falkit.text import quoted
from falkit.upload_records import UploadRecords, UploadRecordsFactory

LOG = logging.getLogger(__name__)

_DEFAULT_ASK = usd(DEFAULT_CONFIRM_ABOVE_USD)


def project_folder(text: str) -> Path:
    """An existing folder, made absolute, so a typo is refused instead of matching no call."""
    folder = Path(os.path.abspath(text))
    if not folder.is_dir():
        raise argparse.ArgumentTypeError(f"{text!r} is not a folder")
    return folder


def series_id(text: str) -> str:
    """A series id as a plan writes it, so a typo is refused before any plan is read."""
    problem = id_problem(text)
    if problem is not None:
        raise argparse.ArgumentTypeError(f"the series id {quoted(text)} {problem}")
    return text


def tries(text: str) -> int:
    """How many retakes: a whole number above zero."""
    try:
        count = int(text.strip())
    except ValueError:
        count = 0
    if count < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of tries above 0")
    return count


def allow_retakes(session: LedgerSession, allowance: Allowance) -> tuple[str, ...]:
    """The caps again with the allowance, so an older falkit reads the row as a whole budget."""
    budget = session.state.budget
    if budget is None:
        raise Refusal(
            "no budget is set, so there is nothing to allow retakes within; "
            "the user sets one with `falkit budget set`"
        )
    if allowance.until < session.today():
        raise Refusal(
            f"the allowance would end on {allowance.until}, before today ({session.today()})"
        )
    session.append(
        "budget",
        total_usd=budget.total_usd,
        daily_usd=budget.daily_usd,
        confirm_above_usd=budget.confirm_above_usd,
        since=budget.since,
        allow_usd=allowance.usd,
        allow_tries=allowance.tries,
        allow_until=allowance.until,
        allow_reason=allowance.reason,
    )
    LOG.info("retake allowance set: %s", allowance_text(allowance))
    lines = [
        f"retake allowance set: {allowance_text(allowance)}",
        f"in the user's words: {allowance.reason}",
    ]
    if budget.allowance is not None:
        lines.append(f"replaces: {allowance_text(budget.allowance)}")
    lines.append(f"the caps stay: {caps_text(Caps.of(budget))}")
    return tuple(lines)


def set_budget(session: LedgerSession, caps: Caps) -> tuple[str, ...]:
    earlier = session.state.budget
    session.append(
        "budget",
        total_usd=caps.total_usd,
        daily_usd=caps.daily_usd,
        confirm_above_usd=caps.confirm_above_usd,
        since=caps.since,
    )
    LOG.info("budget set: %s", caps_text(caps))
    lines = [f"budget set: {caps_text(caps)}"]
    if earlier is not None:
        lines.append(f"replaces: {caps_text(Caps.of(earlier))}")
    if earlier is not None and earlier.allowance is not None:
        lines.append(
            f"the retake allowance ({allowance_text(earlier.allowance)}) ends with it; "
            "`falkit budget allow` records a new one from the user's words"
        )
    if caps.daily_usd is not None and caps.daily_usd > caps.total_usd:
        lines.append("note: the daily cap is above the total cap, so it never limits")
    return tuple(lines)


class BudgetCommand:
    name = "budget"
    summary = "set the spending caps, or show what is spent against them"

    def __init__(
        self,
        ledger: LedgerFactory = Ledger.at_default_home,
        schemas: SchemasFactory = PinnedSchemas,
        uploads: UploadRecordsFactory = UploadRecords.at_default_home,
    ) -> None:
        # Opened when a run needs them, so a wrong option fails before the ledger is touched.
        self._ledger = ledger
        self._schemas = schemas
        self._uploads = uploads

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="budget_command", required=True, metavar="action")
        change = actions.add_parser(
            "set",
            help="write the caps; the latest budget replaces the earlier one as a whole",
            description=(
                "Write a budget. It replaces the earlier one as a whole, so a cap that is not "
                "given again is dropped. Without a budget the guard denies every billable call."
            ),
        )
        change.add_argument("--total", required=True, type=positive_usd, help="total cap, dollars")
        change.add_argument("--daily", type=positive_usd, help="cap for one calendar day, dollars")
        change.add_argument(
            "--confirm-above",
            type=usd_amount,
            default=DEFAULT_CONFIRM_ABOVE_USD,
            help=f"ask before a call of this cost or more (default {_DEFAULT_ASK})",
        )
        change.add_argument(
            "--since",
            type=day,
            help="count only calls started on this day or later, as YYYY-MM-DD",
        )
        allow = actions.add_parser(
            "allow",
            help="record the retakes the user allowed in their own words",
            description=(
                "Record a retake allowance on the budget: money, tries and a last day, with the "
                "words the user wrote to give it, kept as they are. Only the user's own words "
                "make one. The caps and the guard's questions still hold; `budget set` ends it."
            ),
        )
        allow.add_argument("--usd", required=True, type=positive_usd, help="money, dollars")
        allow.add_argument("--tries", required=True, type=tries, help="how many retakes")
        allow.add_argument(
            "--until", required=True, type=day, help="the last day it holds, as YYYY-MM-DD"
        )
        allow.add_argument(
            "--reason", required=True, type=words, help="the user's words, as they wrote them"
        )
        show = actions.add_parser(
            "show",
            help="print the caps, what is charged and held, and what is left",
            description=(
                "Print the caps and, against the total and for today, what is charged (firm) "
                "and held (a worst case still counted) and what is left."
            ),
        )
        show.add_argument(
            "--project",
            nargs="?",
            const=".",
            type=project_folder,
            metavar="DIR",
            help="also split the money by where each call was made: in DIR or a folder inside "
            "it, by the folder the session recorded, and elsewhere; DIR is the working folder "
            "when left out. The caps still count every call",
        )
        show.add_argument(
            "--series",
            type=series_id,
            metavar="SERIES_ID",
            help="also split the money by series: the calls that a --plan of this series takes, "
            "as `ledger export` ties a call to its plan, and the rest. The caps still count "
            "every call",
        )
        show.add_argument(
            "--plan",
            action="append",
            type=Path,
            metavar="FILE",
            help="a plan.json that --series ties calls by; give it again for each episode",
        )
        show.add_argument("--json", action="store_true", help="print JSON")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.budget_command == "set":
            caps = Caps(args.total, args.daily, args.confirm_above, args.since)
            return write_row(self._ledger(), lambda session: set_budget(session, caps), out, err)
        if args.budget_command == "allow":
            given = Allowance(args.usd, args.tries, args.until, args.reason)
            return write_row(
                self._ledger(), lambda session: allow_retakes(session, given), out, err
            )
        return self._show(args, out, err)

    def _show(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        folder: Path | None = args.project
        wanted: str | None = args.series
        plans = _series_plans(wanted, args.plan or [])
        with self._ledger().locked() as session:
            state = session.state
            spend = session.spend()
            today = session.today()
            project: FolderSpend | None = (
                None if folder is None else folder_spend(state, today, session.day_of, folder)
            )
            series: SeriesSpend | None = (
                None
                if wanted is None
                else series_spend(state, today, session.day_of, self._tie(wanted, plans, state))
            )
            outlook = outlook_of(state, spend)
            view: BudgetView = view_of(state, spend, today, outlook, project, series=series)
        if args.json:
            out.write(to_json({**show_document(view), "ledger": damage_document(state)}))
        else:
            out.write(show_text(view))
        return report_damage(state, err)

    def _tie(self, wanted: str, plans: list[Plan], state: LedgerState) -> SeriesTie:
        schemas = PlanSchemas(self._schemas())
        statuses = [
            status_as_sent(plan, state, schemas, links_for(plan, self._uploads)) for plan in plans
        ]
        return series_tie(wanted, statuses)


def _series_plans(wanted: str | None, files: list[Path]) -> list[Plan]:
    """The plans --series ties calls by, read before the ledger, so a bad one opens nothing."""
    if wanted is None:
        if files:
            raise ValueError("--plan names the plans that --series ties by: give --series too")
        return []
    if not files:
        raise ValueError(f"--series {wanted} needs the plans of its episodes: give --plan for each")
    plans = [read_plan(each) for each in files]
    if not any(series_of(plan) == wanted for plan in plans):
        named = ", ".join(f"{plan.plan_id} ({series_of(plan) or 'no series'})" for plan in plans)
        raise ValueError(f"no plan given makes an episode of the series {wanted}: {named}")
    LOG.debug("series %s is tied through %d plan(s)", wanted, len(plans))
    return plans
