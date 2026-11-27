"""The `falkit ledger` command: lists the calls of the ledger, or exports them for a plan."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_REFUSED, PROG, refuse
from falkit.config import LEDGER_NAME
from falkit.journal_rows import Row
from falkit.journal_store import Journal, JournalFactory
from falkit.ledger import Ledger, LedgerFactory, LedgerSession
from falkit.ledger_cli_args import day, home_folder
from falkit.ledger_cli_write import Refusal, require_call, write_row
from falkit.ledger_derived import DERIVED_TOPIC, HOWS, DerivedFile
from falkit.ledger_entry import ENTRY_STATES
from falkit.ledger_export import Export, export_document
from falkit.ledger_export_file import store_export
from falkit.ledger_export_observed import TakeFactsBuilder
from falkit.ledger_export_qc import QcBuilder
from falkit.ledger_export_report import left_out_notice, summary_document, summary_text
from falkit.ledger_file import LedgerFile
from falkit.ledger_report import CallFilter, listing_document, listing_text
from falkit.ledger_report_guard import damage_document, report_damage
from falkit.ledger_state import LedgerState
from falkit.media_files import sha256_of
from falkit.media_links import links_for
from falkit.plan_loader import read_plan
from falkit.plan_schema import PlanSchemas, SchemasFactory
from falkit.plan_status import status_as_sent
from falkit.qc_record import journal_rows
from falkit.report_json import to_json
from falkit.schemas import PinnedSchemas
from falkit.upload_records import UploadRecords, UploadRecordsFactory

LOG = logging.getLogger(__name__)


class LedgerCommand:
    name = "ledger"
    summary = (
        "list the calls of the ledger, export them as a generation-ledger document, or record "
        "a file made from a fetched one"
    )

    def __init__(
        self,
        ledger: LedgerFactory = Ledger.at_default_home,
        schemas: SchemasFactory = PinnedSchemas,
        uploads: UploadRecordsFactory = UploadRecords.at_default_home,
        journal: JournalFactory = Journal.at_default_home,
    ) -> None:
        # Opened when a run needs them, so a wrong option fails before any is read.
        self._ledger = ledger
        self._schemas = schemas
        self._uploads = uploads
        self._journal = journal

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="ledger_command", required=True, metavar="action")
        show = actions.add_parser(
            "show",
            help="one line for each call, and the totals",
            description=(
                "Print one line for each call of the ledger: its state, endpoint, what was "
                "reserved, what is charged (firm) or held (a worst case still counted), when "
                "it ran and its request id. A damaged ledger is reported, never repaired."
            ),
        )
        show.add_argument(
            "--since", type=day, help="only calls that began on this day or later, as YYYY-MM-DD"
        )
        show.add_argument("--state", choices=ENTRY_STATES, help="only calls in this state")
        show.add_argument("--json", action="store_true", help="print JSON")
        export = actions.add_parser(
            "export",
            help="write the ledger as a generation-ledger document, tied to a plan",
            description=(
                "Write the generation-ledger document: one entry for each call that `plan status` "
                "takes for a request of the plan, with its step_id, plan_id, take and links, "
                "and for each call named with --call, which stays ad hoc when no request takes "
                "it. The calls of the shared ledger that belong to another project are left "
                "out, and their number is told. Give --plan once for each plan "
                "whose calls the document should tie, such as the plan a recast wrote: the first "
                "plan names the document and wins a call that two take. Each fetched file carries "
                "the findings of the judge on its bytes and what was decided on them (`qc`). "
                "--home adds the ledger and journal of another fal-media home, such as the one "
                "an earlier session of the film ran under; they are read without their lock, "
                "and nothing is written there. The document is printed, or written to --out, "
                "which is never replaced."
            ),
        )
        export.add_argument(
            "--plan",
            required=True,
            action="append",
            type=Path,
            help="the plan.json to tie to; give it again for a plan of retakes (the first wins)",
        )
        export.add_argument(
            "--call",
            action="append",
            dest="named",
            metavar="TOOL_USE_ID",
            help="also export this call of the ledger, though no request of the plans takes it; "
            "give it again for more",
        )
        export.add_argument(
            "--home",
            action="append",
            type=home_folder,
            metavar="DIR",
            help="also read the ledger of this other fal-media home, never writing there; give "
            "it again for more",
        )
        export.add_argument("--out", type=Path, help="write the document to this new file")
        export.add_argument(
            "--json", action="store_true", help="with --out, print the summary as JSON"
        )
        derive = actions.add_parser(
            "derive",
            help="record a file made here from a fetched file of a call, such as a crop",
            description=(
                "Record that FILE was made on this machine from SOURCE, a file the call fetched, "
                "by a crop, trim, scale or retime. The export lists it after the call's files with "
                "`derived_from`, so the edit binds it to the call and its request. A file recorded "
                "again replaces its earlier row."
            ),
        )
        derive.add_argument(
            "call", metavar="CALL", help="the tool_use_id or request id of the call"
        )
        derive.add_argument("file", metavar="FILE", help="the file made from the source")
        derive.add_argument(
            "--from", dest="source", required=True, metavar="SOURCE", help="the fetched file"
        )
        derive.add_argument("--how", required=True, choices=HOWS, help="what was done to it")
        derive.add_argument(
            "--step",
            metavar="REQUEST",
            help="the request of the plan the file is for; needed when one call is cut into files "
            "for several requests (adopt the call for each with `plan adopt --call`)",
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.ledger_command == "show":
            return self._show(args, out, err)
        if args.ledger_command == "derive":
            return self._derive(args, out, err)
        return self._export(args, out, err)

    def _derive(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        made, source = Path(args.file).resolve(), Path(args.source).resolve()
        for path in (made, source):
            if not path.is_file():
                LOG.warning("refused: %s is not a file", path)
                return refuse(PROG, err, Refusal(f"{path} is not a file"), EXIT_REFUSED)
        made_sha, size = sha256_of(made)
        source_sha, _ = sha256_of(source)

        def record(session: LedgerSession) -> tuple[str, ...]:
            entry = require_call(session.state, args.call)
            if all(file.get("sha256") != source_sha for file in entry.files):
                raise Refusal(
                    f"{source.name} is no file that {entry.tool_use_id} fetched (sha256 "
                    f"{source_sha[:12]}); give the take as it was fetched"
                )
            try:
                derived = DerivedFile(
                    entry.tool_use_id, str(made), size, made_sha, source_sha, args.how, args.step
                )
            except ValueError as error:
                raise Refusal(str(error)) from error
            session.append("note", topic=DERIVED_TOPIC, **derived.row_fields())
            LOG.info("%s: %s is a %s of %s", entry.tool_use_id, made, args.how, source)
            return (
                f"{made.name} is recorded as a {args.how} of {source.name} ({entry.tool_use_id})",
            )

        return write_row(self._ledger(), record, out, err)

    def _show(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        wanted = CallFilter(args.state, args.since)
        with self._ledger().locked() as session:
            state = session.state
            every = tuple(state.entries.values())
            shown = tuple(entry for entry in every if wanted.keeps(entry, session.day_of))
        if args.json:
            listing = {**listing_document(shown, len(every)), "ledger": damage_document(state)}
            out.write(to_json(listing))
        else:
            out.write(listing_text(shown, len(every)))
        return report_damage(state, err)

    def _export(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            export, state = self._folded(args.plan, args.home or [], args.named or [], err)
        except Refusal as error:
            LOG.warning("refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        target: Path | None = args.out
        if target is None:
            out.write(to_json(export.document))
        else:
            try:
                store_export(target, export, state)
            except Refusal as error:
                LOG.warning("refused: %s", error)
                return refuse(PROG, err, error, EXIT_REFUSED)
            out.write(
                to_json(summary_document(target, export, state))
                if args.json
                else summary_text(target, export)
            )
        err.write(left_out_notice(export, calls=target is None))
        return report_damage(state, err)

    def _folded(
        self, plan_files: list[Path], homes: list[Path], named: list[str], err: TextIO
    ) -> tuple[Export, LedgerState]:
        """The ledger folded for the plans; they are read first, so a bad file opens nothing."""
        plans = [read_plan(plan_file) for plan_file in plan_files]
        schemas = PlanSchemas(self._schemas())
        ledger = self._ledger()
        others = [_other_home(home, err) for home in _distinct(homes, ledger.path)]
        rows = _journal_rows(self._journal, err)
        for _, journal in others:
            rows += _journal_rows(journal, err)
        with ledger.locked() as session:
            state = _read_as_one(session.state, [other for other, _ in others])
            _require_known(named, state)
            statuses = [
                status_as_sent(plan, state, schemas, links_for(plan, self._uploads))
                for plan in plans
            ]
            facts = TakeFactsBuilder(rows)
            export = export_document(
                statuses, state, session.now(), QcBuilder(rows), facts, frozenset(named)
            )
        return export, state


def _require_known(named: list[str], state: LedgerState) -> None:
    unknown = [call for call in dict.fromkeys(named) if call not in state.entries]
    if unknown:
        raise Refusal(f"--call names no call of the ledger: {', '.join(unknown)}")


def _journal_rows(journal: JournalFactory, err: TextIO) -> tuple[Row, ...]:
    rows, note = journal_rows(journal)
    if note is not None:
        err.write(f"{PROG}: warning: {note}\n")
    return rows


def _distinct(homes: list[Path], own_ledger: Path) -> list[Path]:
    """Each other home once; the home of this session is read under its lock anyway."""
    if own_ledger.parent.resolve() in homes:
        raise Refusal(
            f"{own_ledger.parent} is the home of this session, which is always read: give "
            "--home only for another"
        )
    if len(set(homes)) != len(homes):
        raise Refusal("a home is given twice: give each --home once")
    return homes


def _other_home(home: Path, err: TextIO) -> tuple[LedgerState, JournalFactory]:
    """The ledger of another home, read without its lock, and its journal to read the same way."""
    path = home / LEDGER_NAME
    if not path.is_file():
        raise Refusal(f"there is no ledger at {path}: --home names the folder that holds one")
    state = LedgerState.replay(LedgerFile(path).read())
    if state.damaged:
        raise Refusal(
            f"the ledger at {path} has {len(state.damaged)} damaged line(s), so it may lack "
            f"calls; falkit never repairs a ledger: run `falkit doctor` with FAL_MEDIA_HOME={home}"
        )
    if state.torn_tail is not None:
        # Read without the lock, so a row that another session is writing may be cut off.
        err.write(
            f"{PROG}: warning: the ledger at {path} ends in a cut-off row, which is left out\n"
        )
    LOG.info("read %d call(s) of %s without its lock", len(state.entries), path)
    return state, lambda: Journal(home)


def _read_as_one(own: LedgerState, others: list[LedgerState]) -> LedgerState:
    if not others:
        return own
    try:
        return LedgerState.merged([own, *others])
    except ValueError as error:
        raise Refusal(f"{error}: give each home once, and never a copy of another") from error
