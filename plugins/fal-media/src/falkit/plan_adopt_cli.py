"""The `falkit plan adopt` action: passed work stands for reworded requests."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.journal_calls import JournalCall, join
from falkit.journal_store import Journal, JournalFactory, JournalRead
from falkit.judge_plan_file import read_plan_file, replace_plan_file
from falkit.ledger import LedgerSession
from falkit.ledger_cli_args import words
from falkit.ledger_cli_write import Refusal, require_intact
from falkit.ledger_state import LINK_TOPIC
from falkit.media_files import sha256_of
from falkit.media_links import links_for
from falkit.plan_adopt import AdoptionRun, Adoptions, Decision, LoneAdoption, OldPlan
from falkit.plan_adopt_carry import CarryResult, FixCarry
from falkit.plan_adopt_render import AdoptReport, adopt_document, adopt_text
from falkit.plan_checks import Review
from falkit.plan_link import legacy_calls
from falkit.plan_loader import load_plan
from falkit.plan_model import Plan
from falkit.plan_order import order_problems
from falkit.plan_render import check_document, check_text, ledger_notice, uploads_notice
from falkit.plan_schema import PlanSchemas
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus, status_as_sent
from falkit.report_json import to_json
from falkit.strict_json import StrictJsonError
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

_IDS_SHOWN = 8
_ID_CHARS = 40


class _Unusable(Exception):
    """A plan file that cannot take part: it breaks the contract or the order of its requests."""

    def __init__(self, path: Path, problems: tuple[str, ...]) -> None:
        super().__init__(f"{path}: {len(problems)} problem(s)")
        self.path = path
        self.problems = problems


def _read(path: Path) -> Plan:
    """Reads a plan file, which must fit the contract and keep its requests in order."""
    try:
        parsed = load_plan(path)
    except StrictJsonError as error:
        LOG.warning("plan %s is not strict JSON: %s", path, error)
        raise _Unusable(path, (str(error),)) from error
    if parsed.plan is None:
        raise _Unusable(path, parsed.problems)
    # An id used twice or a link that leads later would make the walk of the requests wrong.
    problems = order_problems(parsed.plan)
    if problems:
        raise _Unusable(path, problems)
    return parsed.plan


def _record(session: LedgerSession, decisions: tuple[Decision, ...]) -> int:
    """Appends one `adopted` row for each adopted request, in the order of the plan."""
    written = 0
    for decision in decisions:
        if decision.adoption is None:
            continue
        fields = asdict(decision.adoption)
        del fields["at"]
        session.append("adopted", **fields)
        written += 1
    LOG.info("%d adoption(s) were written to the ledger", written)
    return written


class AdoptAction:
    name = "adopt"
    summary = "let passed work of an earlier export stand for the requests whose wording changed"
    description = (
        "Take the passed calls of OLD for the requests of NEW whose input differs only in its "
        "prompt. A request is adopted when it has no verified take of its own, OLD has a request "
        "of the same id, kind and endpoint whose chosen take is verified and was not judged "
        "redo, and the two inputs, resolved the way `plan next` sends them, are equal apart from "
        "the prompt. Where OLD repaired the picture with fixes or drew it again, the call of the "
        "last link that the judge or a user passed stands for it, a redraw compared by its own "
        "input; a link that only a person looked at does not. "
        "The adoption is a row of the ledger and holds only while the input of the request stays "
        "what it was; a later change makes the request planned again. Nothing is sent to fal and "
        "nothing is paid."
    )

    def __init__(
        self, sources: PlanSources, journal: JournalFactory = Journal.at_default_home
    ) -> None:
        self._sources = sources
        self._journal = journal

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="NEW", help="the new plan.json")
        parser.add_argument(
            "--from",
            dest="old",
            default=None,
            type=Path,
            metavar="OLD",
            help="the earlier plan.json whose passed calls may stand for the new requests",
        )
        parser.add_argument(
            "--legacy",
            action="store_true",
            help="instead of --from: link the calls this plan made before markers carried its "
            "scope, so status and next see them as its own",
        )
        parser.add_argument(
            "--call",
            dest="lone",
            default=None,
            metavar="TOOL_USE_ID",
            help="instead of --from: let this call, made outside any plan, stand for the one "
            "request --step names; the inputs are not compared, so --reason is what it rests on",
        )
        parser.add_argument(
            "--reason",
            required=True,
            type=words,
            help="why the calls may stand, such as 'wording of the prompts only'",
        )
        parser.add_argument(
            "--step",
            action="append",
            metavar="ID",
            help="look at this request only, repeated for more; the conditions still apply",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="list what would be adopted and write nothing"
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if [args.old is not None, args.legacy, args.lone is not None].count(True) != 1:
            raise ValueError("give exactly one of --from OLD, --legacy and --call TOOL_USE_ID")
        if args.legacy:
            return self._link(args, out, err)
        if args.lone is not None:
            return self._lone(args, out, err)
        if args.plan.resolve() == args.old.resolve():
            raise ValueError(f"{args.plan} is both the new and the old plan; give two plan files")
        try:
            new, old = _read(args.plan), _read(args.old)
        except _Unusable as error:
            return self._refuse(error, args.json, out, err)
        only = self._selected(new, args.step)
        try:
            report = self._adopt(new, old, args, only)
        except Refusal as error:
            LOG.warning("adopt refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        status = report.status
        out.write(to_json(adopt_document(report)) if args.json else adopt_text(report))
        err.write(ledger_notice(status) + uploads_notice(status) + report.journal_note)
        return EXIT_OK

    def _lone(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.step is None or len(set(args.step)) != 1:
            raise ValueError("--call stands for exactly one request; name it with one --step")
        try:
            plan = _read(args.plan)
        except _Unusable as error:
            return self._refuse(error, args.json, out, err)
        only = frozenset(args.step)
        self._selected(plan, args.step)
        try:
            report = self._adopt_lone(plan, args, only)
        except Refusal as error:
            LOG.warning("adopt refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        out.write(to_json(adopt_document(report)) if args.json else adopt_text(report))
        err.write(ledger_notice(report.status) + uploads_notice(report.status))
        return EXIT_OK

    def _adopt_lone(
        self, plan: Plan, args: argparse.Namespace, only: frozenset[str]
    ) -> AdoptReport:
        """Decides under the ledger lock, so no call lands between the look and the row."""
        schemas = PlanSchemas(self._sources.schemas())
        with self._sources.ledger().locked() as session:
            if not args.dry_run:
                require_intact(session.state)
            call = session.state.find(args.lone)
            if call is None:
                raise Refusal(f"the ledger has no call {quoted(args.lone)}")
            links = links_for(plan, self._sources.uploads)
            run = AdoptionRun(plan.plan_id, args.reason, session.now(), only)
            engine = LoneAdoption(run, call)
            status = status_as_sent(plan, session.state, schemas, links, adopter=engine)
            decisions = tuple(engine.decisions)
            written = 0 if args.dry_run else _record(session, decisions)
        intact = links is None or links.intact
        return AdoptReport(
            str(args.plan),
            None,
            args.reason,
            args.dry_run,
            decisions,
            written,
            replace(status, uploads_intact=intact),
            lone_call=call.tool_use_id,
        )

    def _link(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            plan = _read(args.plan)
        except _Unusable as error:
            return self._refuse(error, args.json, out, err)
        schemas = PlanSchemas(self._sources.schemas())
        try:
            with self._sources.ledger().locked() as session:
                if not args.dry_run:
                    require_intact(session.state)
                found = legacy_calls(plan, session.state, schemas)
                if found and not args.dry_run:
                    ids = [entry.tool_use_id for entry in found]
                    session.append(
                        "note", topic=LINK_TOPIC, plan_id=plan.plan_id, calls=ids, text=args.reason
                    )
                    LOG.info("%d call(s) linked to plan %s", len(ids), plan.plan_id)
        except Refusal as error:
            LOG.warning("adopt refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        ids = [clipped(entry.tool_use_id, _ID_CHARS) for entry in found]
        verb = "would link" if args.dry_run else "linked"
        if args.json:
            out.write(
                to_json(
                    {
                        "plan_id": plan.plan_id,
                        "dry_run": args.dry_run,
                        "linked": [e.tool_use_id for e in found],
                    }
                )
            )
        else:
            shown = ", ".join(ids[:_IDS_SHOWN]) + (", ..." if len(ids) > _IDS_SHOWN else "")
            out.write(
                f"{verb} {len(ids)} call(s) to plan {plan.plan_id}"
                + (f": {shown}\n" if ids else "\n")
            )
        return EXIT_OK

    @staticmethod
    def _refuse(error: _Unusable, as_json: bool, out: TextIO, err: TextIO) -> int:
        """Says why a plan cannot be used; the problems are the answer, so text goes to `err`."""
        LOG.warning("plan %s: %d problem(s) stop it", error.path, len(error.problems))
        review = Review(None, error.problems, plan_problems=error.problems)
        if as_json:
            out.write(to_json(check_document(str(error.path), review)))
        else:
            err.write(check_text(str(error.path), review))
        return EXIT_FAILED

    @staticmethod
    def _selected(plan: Plan, steps: list[str] | None) -> frozenset[str] | None:
        if steps is None:
            return None
        known = {step.id for step in plan.steps}
        for wanted in steps:
            if wanted not in known:
                ids = ", ".join(clipped(step.id, _ID_CHARS) for step in plan.steps[:_IDS_SHOWN])
                more = ", ..." if len(plan.steps) > _IDS_SHOWN else ""
                raise ValueError(
                    f"the new plan has no request {quoted(wanted)}; its requests are {ids}{more}"
                )
        return frozenset(steps)

    def _adopt(
        self, new: Plan, old: Plan, args: argparse.Namespace, only: frozenset[str] | None
    ) -> AdoptReport:
        """Decides under the ledger lock, so no call lands between the look and the rows."""
        schemas = PlanSchemas(self._sources.schemas())
        digest = sha256_of(args.old)[0]
        new_file, old_file = read_plan_file(args.plan), read_plan_file(args.old)
        with self._sources.ledger().locked() as session:
            if not args.dry_run:
                require_intact(session.state)

            def status_of(plan: Plan) -> PlanStatus:
                links = links_for(plan, self._sources.uploads)
                return status_as_sent(plan, session.state, schemas, links)

            earlier = OldPlan(status_of(old), _shown_name(args.old), digest)
            run = AdoptionRun(new.plan_id, args.reason, session.now(), only)
            calls, journal_note = self._calls()
            # A run limited to some requests leaves the plan file alone.
            carry = (
                FixCarry(earlier.status, old_file.document, calls, status_of).carry(
                    new, new_file.document
                )
                if only is None
                else CarryResult(new_file.document, new)
            )
            new_links = links_for(carry.plan, self._sources.uploads)
            engine = Adoptions(earlier, run, calls)
            status = status_as_sent(carry.plan, session.state, schemas, new_links, adopter=engine)
            decisions = tuple(engine.decisions)
            if carry.changed and not args.dry_run:
                replace_plan_file(new_file, carry.document)
            written = 0 if args.dry_run else _record(session, decisions)
        intact = new_links is None or new_links.intact
        return AdoptReport(
            str(args.plan),
            earlier,
            args.reason,
            args.dry_run,
            decisions,
            written,
            replace(status, uploads_intact=intact),
            journal_note,
            carry,
        )

    def _calls(self) -> tuple[dict[str, JournalCall], str]:
        """The journal's calls by id, and a warning where it has lines that could not be read."""
        # An unreadable journal stops the run: the judge's verdicts live only there.
        read = self._journal().read()
        note = "" if read.intact else _journal_notice(read)
        return {call.call: call for call in join(read.rows)}, note


def _journal_notice(read: JournalRead) -> str:
    found = []
    if read.damaged:
        found.append(f"{len(read.damaged)} damaged line(s)")
    if read.torn_tail is not None:
        found.append("a cut-off last row")
    return (
        f"falkit: warning: the journal has {' and '.join(found)}; a verdict of the judge in "
        "them was not seen, so a flagged picture may look unjudged\n"
    )


def _shown_name(path: Path) -> str:
    """The plan's folder and file name: two exports of one film are often both `plan.json`."""
    folder = path.resolve().parent.name
    return f"{folder}/{path.name}" if folder else path.name
