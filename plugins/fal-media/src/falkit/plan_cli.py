"""The `falkit plan` command: checks a plan, offers its next request, shows its status, adopts."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from falkit.budget_report import RetakeCheck
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING, EXIT_REFUSED, PROG, refuse
from falkit.cover_cli import CoverAction
from falkit.cutin_cli import CutinsAction
from falkit.estimate_cli import price_plan
from falkit.estimate_render import Priced, stale_notice
from falkit.failure_registry import shipped_registry
from falkit.fill_gap import Fill, Gap, fills_for, gap_document, gap_text, gaps_of, voice_over
from falkit.handle_cost import handles_document, handles_text, plan_handles
from falkit.journal_calls import JournalCall, join
from falkit.journal_prevention import due_preventions, profiles
from falkit.journal_rows import Row
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_redraw_prompt import asks_for_writing
from falkit.judge_status import (
    FileJudgement,
    PlanJudgement,
    accept_unjudged,
    judge_plan,
    lacking,
    lacking_pairs,
    prefiltered_text,
    unpaired_text,
    waivable,
    waived_files,
    waived_pairs,
)
from falkit.ledger_cli_write import Refusal
from falkit.ledger_file import LedgerStorageError
from falkit.media_files import sha256_of
from falkit.media_links import reuse_notice
from falkit.plan_adopt_cli import AdoptAction
from falkit.plan_candidates import CandidatesAction, candidate_count, key_steps
from falkit.plan_fill_cli import FillAction
from falkit.plan_hold import holds_of, journal_qc
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_next import (
    NextStep,
    Offer,
    Verdict,
    choose,
    refused_calls,
    retake,
    retakes_since,
    standings,
    user_passed,
)
from falkit.plan_redraw_wait import awaiting_redraw
from falkit.plan_render import (
    check_document,
    check_text,
    ledger_notice,
    next_document,
    next_text,
    premise_notice,
    problems_document,
    problems_notice,
    status_document,
    status_text,
    uploads_notice,
)
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus, takes_wanted
from falkit.qc_record import journal_rows
from falkit.report_json import to_json
from falkit.text import shell_word

LOG = logging.getLogger(__name__)

PlanJudge = Callable[[PlanSources, Path, JournalFactory], PlanJudgement]

_ACTIONS = (
    ("check", "list every problem of a plan, with its place"),
    ("next", "show the next request to run, with the exact input to send"),
    ("status", "show the state of every request, from the ledger of calls"),
)

# 75 means "try again later": a job is out, or a result waits for `falkit fetch`.
_NEXT_EXIT: dict[Verdict, int] = {
    "offer": EXIT_OK,
    "done": EXIT_OK,
    "waiting": EXIT_PENDING,
    "stuck": EXIT_FAILED,
}


def _refuse(what: Inspected, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Says why the plan cannot be used; the problems are the answer, so text goes to `err`."""
    review = what.review
    LOG.warning("plan %s: %d problem(s) stop it", what.path, len(review.problems))
    if not args.json:
        err.write(check_text(what.path, review))
    elif args.plan_command == "next":
        out.write(to_json(problems_document(what.path, review.problems)))
    else:
        out.write(to_json(check_document(what.path, review)))
    return EXIT_FAILED


def _acceptance(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError(
            "--accept-unjudged needs the user's reason for going on without the judge"
        )
    return text.strip()


def _unjudged_text(path: Path, missing: tuple[FileJudgement, ...]) -> str:
    """Why the plan is not done, each file on a line, and the two ways on."""
    plan = shell_word(str(path))
    lines = [
        f"{PROG}: every request is verified, but {len(missing)} chosen file(s) have no current "
        "judge record, so the plan is not done:",
        *(each.as_line() for each in missing),
        f"{PROG}: `falkit judge backfill {plan}` writes their sheets for the judge; only the user "
        f"may accept them unjudged, with `falkit plan next {plan} --accept-unjudged REASON`",
    ]
    return "\n".join(lines) + "\n"


class PlanCommand:
    name = "plan"
    summary = "check a generation plan, get its next request, or see where each request stands"

    def __init__(
        self,
        sources: PlanSources | None = None,
        journal: JournalFactory = Journal.at_default_home,
        judge: PlanJudge = judge_plan,
    ) -> None:
        # Opened when a run needs them, so a missing plan file fails before any of them is read.
        self._sources = PlanSources() if sources is None else sources
        self._journal = journal
        self._judge = judge
        self._adopt = AdoptAction(self._sources, journal)
        self._candidates = CandidatesAction(self._sources)
        self._cutins = CutinsAction(self._sources, journal)
        self._cover = CoverAction(self._sources)
        self._fill = FillAction(self._sources, journal)

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="plan_command", required=True, metavar="action")
        for name, summary in _ACTIONS:
            sub = actions.add_parser(name, help=summary, description=summary)
            sub.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to read")
            sub.add_argument(
                "--json", action="store_true", help="print one JSON document instead of text"
            )
            if name == "check":
                sub.add_argument(
                    "--gaps",
                    action="store_true",
                    help=(
                        "also read the ledger and the journal, and list each take kept shorter "
                        "than its shot plans or than the voice line over it, with the shots that "
                        "could fill the gap, priced"
                    ),
                )
            if name in ("check", "next"):
                sub.add_argument(
                    "--voice-over",
                    action="append",
                    type=voice_over,
                    metavar="SHOT=SECONDS",
                    help=(
                        "the seconds of a voice line heard over a shot, such as s03=4.1; a take "
                        "kept shorter than that leaves a gap even where it matches the plan"
                    ),
                )
            if name == "next":
                sub.add_argument(
                    "--step",
                    metavar="ID",
                    help="offer another take of this request on purpose, not the first ready one",
                )
                sub.add_argument(
                    "--accept-unjudged",
                    type=_acceptance,
                    metavar="REASON",
                    help=(
                        "the user's word to finish though a chosen picture or take has no current "
                        "judge record, or a joint between two passed takes no pair record: a pass "
                        "of the user tagged unjudged goes into the journal for each such file, "
                        "with the joint it accepts"
                    ),
                )
        adopt = actions.add_parser(
            AdoptAction.name, help=AdoptAction.summary, description=AdoptAction.description
        )
        AdoptAction.add_arguments(adopt)
        candidates = actions.add_parser(
            CandidatesAction.name,
            help=CandidatesAction.summary,
            description=CandidatesAction.description,
        )
        CandidatesAction.add_arguments(candidates)
        cutins = actions.add_parser(
            CutinsAction.name, help=CutinsAction.summary, description=CutinsAction.description
        )
        CutinsAction.add_arguments(cutins)
        cover = actions.add_parser(
            CoverAction.name, help=CoverAction.summary, description=CoverAction.description
        )
        CoverAction.add_arguments(cover)
        fill = actions.add_parser(
            FillAction.name, help=FillAction.summary, description=FillAction.description
        )
        FillAction.add_arguments(fill)

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.plan_command == AdoptAction.name:
            return self._adopt.run(args, out, err)
        if args.plan_command == CandidatesAction.name:
            return self._candidates.run(args, out, err)
        if args.plan_command == CutinsAction.name:
            return self._cutins.run(args, out, err)
        if args.plan_command == CoverAction.name:
            return self._cover.run(args, out, err)
        if args.plan_command == FillAction.name:
            return self._fill.run(args, out, err)
        what = inspect_plan(args.plan, self._sources)
        handlers = {"check": self._check, "next": self._next, "status": self._status}
        return handlers[args.plan_command](what, args, out, err)

    def _check(self, what: Inspected, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        review = what.review
        document = check_document(what.path, review)
        text = check_text(what.path, review)
        if review.plan is not None and not review.plan_problems:
            handles = plan_handles(
                review.plan, price_plan(review.plan, what.estimator, what.schemas)
            )
            if handles:
                document["handles"] = handles_document(handles)
                text += handles_text(handles)
        if args.gaps and review.plan is not None and not review.plan_problems:
            gaps = self._gaps(what, err, args.voice_over)
            document["gaps"] = [gap_document(gap, fills) for gap, fills in gaps]
            text += "".join(gap_text(*each) for each in gaps)
        out.write(to_json(document) if args.json else text)
        return EXIT_FAILED if review.problems else EXIT_OK

    def _gaps(
        self, what: Inspected, err: TextIO, voice: list[tuple[str, float]] | None = None
    ) -> list[tuple[Gap, tuple[Fill, ...]]]:
        """Each take the cut keeps shorter than the shot needs, with what could fill the gap."""
        status = status_of(what, self._sources)
        steps = {step.id: step for step in status.plan.steps}
        found = gaps_of(status, self._rows(err), voice=dict(voice or ()))
        return [
            (gap, fills_for(gap, steps[gap.step_id], what.estimator, what.schemas)) for gap in found
        ]

    def _status(self, what: Inspected, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        plan = what.review.plan
        if plan is None:
            return _refuse(what, args, out, err)
        status = self._counted(status_of(what, self._sources), args.plan)
        rows = self._rows(err)
        calls = join(rows)
        found = standings(
            status,
            holds_of(status, journal_qc(rows)),
            refused_calls(status, calls),
            user_passed(status, calls),
            awaiting_redraw(status, user_passed(status, calls)),
        )
        owners = profiles(what.estimator.models)
        used = {owners.get(step.endpoint, step.endpoint) for step in plan.steps}
        writing = {
            owners.get(step.endpoint, step.endpoint)
            for step in plan.steps
            if asks_for_writing(step)
        }
        due = due_preventions(calls, shipped_registry(), owners, among=used, writing=writing)
        out.write(
            to_json(status_document(what.path, status, found, due))
            if args.json
            else status_text(status, found, due)
        )
        err.write(
            problems_notice(what.path, len(what.review.problems))
            + ledger_notice(status)
            + uploads_notice(status)
            + premise_notice(status)
        )
        if status.in_flight:
            LOG.info("plan %s: a job is still out", plan.plan_id)
            return EXIT_PENDING
        return EXIT_OK

    def _next(self, what: Inspected, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        review = what.review
        plan = review.plan
        # A fault of the plan as a whole stops every request; a wrong input stops only its own.
        if plan is None or review.plan_problems:
            return _refuse(what, args, out, err)
        status = self._counted(status_of(what, self._sources), args.plan)
        rows = self._rows(err)
        holds = holds_of(status, journal_qc(rows))
        calls = join(rows)
        refused = refused_calls(status, calls)
        decided = user_passed(status, calls)
        redraws = awaiting_redraw(status, decided)
        check: RetakeCheck | None = None
        if args.step is None:
            result = choose(status, what.estimator, holds, refused, decided, redraws)
        else:
            offer = retake(status, args.step, what.estimator, holds, refused)
            result = NextStep("offer", standings(status, holds, refused, decided, redraws), offer)
            check = self._retake_check(status, offer, calls)
        if result.offer is None and result.verdict == "stuck" and review.input_problems:
            return _refuse(what, args, out, err)
        if args.accept_unjudged is not None and result.verdict != "done":
            LOG.warning("plan %s: acceptance asked while it is %s", plan.plan_id, result.verdict)
            error = Refusal(
                "--accept-unjudged is for a plan whose every request is verified; `plan next` "
                f"says {result.verdict} now, so nothing was accepted"
            )
            return refuse(PROG, err, error, EXIT_REFUSED)
        if result.verdict == "done" and not self._judged(
            args.plan, args.accept_unjudged, rows, err
        ):
            LOG.warning("plan %s: done is refused while a chosen file is unjudged", plan.plan_id)
            return EXIT_REFUSED
        if result.verdict == "done" and self._refused_for_gaps(what, err, args.voice_over):
            return EXIT_REFUSED
        out.write(
            to_json(next_document(what.path, result, check))
            if args.json
            else next_text(what.path, result, check)
        )
        if result.offer is not None:
            err.write(stale_notice([Priced(result.offer.step.id, result.offer.estimate)]))
            err.write(self._reuse_notice(status, result.offer.step.id))
            if check is None or check.why_not is None:
                self._remember_offer(result.offer, err)
        err.write(
            problems_notice(what.path, len(review.problems))
            + ledger_notice(status)
            + uploads_notice(status)
            + premise_notice(status)
        )
        LOG.info("plan %s: next is %s", plan.plan_id, result.verdict)
        return _NEXT_EXIT[result.verdict]

    def _remember_offer(self, offer: Offer, err: TextIO) -> None:
        """Tells the guard this input's price was shown; a write that fails only costs an ask."""
        try:
            self._sources.offers().add(
                offer.step.endpoint, offer.sha256, offer.estimate.worst_case_usd
            )
        except LedgerStorageError as error:
            LOG.warning("the offer of %s was not recorded: %s", offer.step.id, error)
            err.write(
                f"{PROG}: warning: the offer was not recorded, so the guard may ask: {error}\n"
            )

    def _refused_for_gaps(
        self, what: Inspected, err: TextIO, voice: list[tuple[str, float]] | None
    ) -> bool:
        """Done waits while a take is kept shorter than its shot needs; the gaps are listed."""
        gaps = self._gaps(what, err, voice)
        if not gaps:
            return False
        LOG.warning("plan %s: done is refused while %d gap(s) are open", what.path, len(gaps))
        err.write(
            f"{PROG}: every request is verified, but {len(gaps)} take(s) are kept shorter than "
            "their shot needs:\n" + "".join(gap_text(*each) for each in gaps)
        )
        return True

    def _reuse_notice(self, status: PlanStatus, step_id: str) -> str:
        """The age of each upload the offered input reuses; the records are read only for one."""
        item = status.status_of(step_id)
        if item is None or not item.media:
            return ""
        records = self._sources.uploads()
        return reuse_notice(step_id, item.media, records.read(), records.now())

    def _counted(self, status: PlanStatus, path: Path) -> PlanStatus:
        """The status with the user's count of candidate takes for these bytes of the plan."""
        if not key_steps(status.plan):
            return status
        state = self._sources.ledger().snapshot()
        count = candidate_count(state, status.plan.plan_id, sha256_of(path)[0])
        return replace(status, candidates=count.n)

    def _retake_check(
        self, status: PlanStatus, offer: Offer, calls: tuple[JournalCall, ...]
    ) -> RetakeCheck | None:
        """The retake allowance against another take; None for a planned take of a request: its
        first, or a key request's candidate."""
        item = status.status_of(offer.step.id)
        if item is None or len(item.entries) < takes_wanted(item, status.candidates):
            return None
        # The status keeps neither the budget nor the ledger's day, so a retake reads it again.
        with self._sources.ledger().locked() as session:
            state, day = session.state, session.today()
        budget = state.budget
        retakes: frozenset[str] = frozenset()
        if budget is not None and budget.allowance is not None:
            retakes = retakes_since(status, calls, budget.set_at)
        LOG.info(
            "plan %s: %s is a retake, %d made since the allowance",
            status.plan.plan_id,
            offer.step.id,
            len(retakes),
        )
        return RetakeCheck.of(state, day, retakes, offer.estimate.worst_case_usd)

    def _rows(self, err: TextIO) -> tuple[Row, ...]:
        """The journal the holds and the user's acceptances are read from; none if it cannot be."""
        rows, note = journal_rows(self._journal)
        if note is not None:
            err.write(f"{PROG}: warning: {note}\n")
        return rows

    def _judged(self, path: Path, reason: str | None, rows: tuple[Row, ...], err: TextIO) -> bool:
        """Every chosen picture and take has a current judge record or the user's acceptance."""
        judged = self._judge(self._sources, path, self._journal)
        missing = lacking(judged, waived_files(rows))
        joints = lacking_pairs(judged, waived_pairs(rows))
        blocked = judged.blocked
        accepted = [each for each in missing if waivable(each)]
        if reason is not None and (accepted or joints):
            faults = accept_unjudged(self._journal, accepted, reason) if accepted else ()
            for pair in joints:
                faults += accept_unjudged(self._journal, pair.sides, reason, pair.joint)
            if faults:
                err.write(f"{PROG}: the journal did not take the user's acceptance of ")
                err.write("; ".join(faults) + "\n")
                return False
            paired = f" and {len(joints)} joint(s)" if joints else ""
            err.write(
                f"{PROG}: the user accepted {len(accepted)} chosen file(s){paired} unjudged\n"
            )
            missing, joints = tuple(each for each in missing if not waivable(each)), ()
        elif reason is not None and not missing and not blocked:
            err.write(f"{PROG}: note: nothing to accept, every chosen file has a current record\n")
        if missing:
            err.write(_unjudged_text(path, missing))
        if joints:
            err.write(unpaired_text(path, joints))
        if blocked:
            LOG.info("%d chosen take(s) wait for the user's word on a prefilter fail", len(blocked))
            err.write(prefiltered_text(blocked))
        return not missing and not joints and not blocked
