"""`falkit plan cutins`: after the first pass over the takes, propose inserts over the masters that
were kept, priced, and write the ones the user picks into the plan. Nothing is sent to fal."""

from __future__ import annotations

import argparse
import copy
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.cutin_limits import CutinLimits, shipped_cutin_limits
from falkit.cutin_propose import (
    Line,
    Moment,
    action_moments,
    cover_moments,
    held_spans,
    lines_over,
    pace_moments,
    prop_moments,
    reaction_moments,
    worth_an_insert,
)
from falkit.cutin_requests import Cutin, CutinRequests, build_cutin, shot_of
from falkit.estimate_core import usd
from falkit.journal_rows import Row
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_motion_file import read_motion
from falkit.judge_plan_file import bump_contract, read_plan_file, replace_plan_file
from falkit.judge_repoint import position_of, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import Inspected, inspect_plan, new_problems, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_render import check_text
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus
from falkit.qc_record import file_qc, journal_rows
from falkit.report_json import to_json
from falkit.set_fields import SET_HELP, set_field
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.trim_window import kept_extent

LOG = logging.getLogger(__name__)

# The first series of the generation-plan contract that has `insert`.
INSERT_CONTRACT = "0.11.0"
_NOTHING_RUNS = (
    "nothing runs: `falkit plan cutins PLAN --add ID` writes a cut-in into the plan, and the "
    "guard asks again before any of it is sent"
)


@dataclass(frozen=True)
class Offered:
    """A cut-in with the requests that make it."""

    cutin: Cutin
    requests: CutinRequests

    def line(self) -> str:
        moment = self.cutin.moment
        first = (
            f"cut-in {self.cutin.id} over {self.cutin.shot} at {moment.at_s:.2f} s for "
            f"{self.cutin.seconds:g} s: {moment.why}"
        )
        take = self.requests.take
        second = (
            f"  still {self.requests.still['id']}, then take {take['id']} on {take['endpoint']}"
        )
        if self.requests.prices is None:
            return f"{first}\n{second}; {self.requests.note}\n"
        return (
            f"{first}\n{second}; expected {usd(self.requests.expected_usd or 0)}, "
            f"worst case {usd(self.requests.worst_case_usd or 0)}\n{self._after()}"
        )

    def _after(self) -> str:
        if self.cutin.moment.kind != "cover":
            return ""
        return (
            f"  once {self.cutin.id} is kept: falkit review --covered-by {self.cutin.id} "
            f"passes {self.cutin.master.id} under it\n"
        )

    def document(self) -> dict[str, object]:
        found: dict[str, object] = {
            "id": self.cutin.id,
            "over": self.cutin.shot,
            "master": self.cutin.master.id,
            "kind": self.cutin.moment.kind,
            "at_s": round(self.cutin.moment.at_s, 3),
            "seconds": self.cutin.seconds,
            "why": self.cutin.moment.why,
            "requests": [self.requests.still["id"], self.requests.take["id"]],
        }
        if self.requests.prices is not None:
            found["expected_usd"] = self.requests.expected_usd
            found["worst_case_usd"] = self.requests.worst_case_usd
        return found


class CutinsAction:
    name = "cutins"
    summary = "propose inserts over the takes kept in a first pass, or write chosen ones"
    description = (
        "After a first pass over the takes, read the scan, the kept window and (with --package) "
        "the voice over each kept master take, and propose close inserts over it: a close still "
        "edited from a frame of the take, then a short take that opens on it, each laid over the "
        "master with `insert`. Priced; nothing is sent to fal. --add ID writes the cut-ins you "
        "name into the plan file."
    )

    def __init__(
        self, sources: PlanSources, journal: JournalFactory = Journal.at_default_home
    ) -> None:
        self._sources = sources
        self._journal = journal

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to read")
        parser.add_argument(
            "--package",
            type=Path,
            metavar="FILE",
            help="the production package, for the voice lines over each master",
        )
        parser.add_argument(
            "--add",
            action="append",
            metavar="ID",
            default=[],
            help="write this proposed cut-in into the plan file; repeat for several",
        )
        parser.add_argument(
            "--set",
            action="append",
            type=set_field,
            default=[],
            dest="set_fields",
            metavar="FIELD=VALUE",
            help=f"with --add, for the take of each cut-in: {SET_HELP}",
        )
        parser.add_argument("--json", action="store_true", help="print one JSON document")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        what = inspect_plan(args.plan, self._sources)
        review = what.review
        if review.plan is None or review.plan_problems:
            LOG.warning("plan %s has problems, so no cut-in is proposed", args.plan)
            err.write(check_text(what.path, review))
            return EXIT_FAILED
        try:
            package = _package(args.package)
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        notes: list[str] = []
        offered = self._offered(what, package, notes, err)
        for note in notes:
            err.write(f"{PROG}: {note}\n")
        if args.add:
            return self._write(what, args, offered, out, err)
        out.write(_document(offered) if args.json else _text(offered, args.plan))
        return EXIT_OK

    def _offered(
        self, what: Inspected, package: Mapping[str, object], notes: list[str], err: TextIO
    ) -> list[Offered]:
        status = status_of(what, self._sources)
        rows, note = journal_rows(self._journal)
        if note is not None:
            err.write(f"{PROG}: warning: {note}\n")
        proposer = _Proposer(what, status, rows, package, shipped_cutin_limits(), notes)
        return [each for item in status.steps for each in proposer.over(item.step)]

    def _write(
        self,
        what: Inspected,
        args: argparse.Namespace,
        offered: Sequence[Offered],
        out: TextIO,
        err: TextIO,
    ) -> int:
        by_id = {each.cutin.id: each for each in offered}
        unknown = [name for name in args.add if name not in by_id]
        if unknown:
            error = Refusal(
                f"no proposed cut-in {', '.join(unknown)}; the proposals now are "
                f"{', '.join(by_id) or 'none'}, so nothing was written"
            )
            return refuse(PROG, err, error, EXIT_REFUSED)
        try:
            written = _add_to_file(
                what,
                self._sources,
                args.plan,
                [by_id[name] for name in dict.fromkeys(args.add)],
                dict(args.set_fields),
            )
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        LOG.info("plan %s: %d cut-in(s) written", args.plan, len(written))
        out.write(
            "".join(
                f"added {each.cutin.id}: {each.requests.still['id']}, {each.cutin.id}\n"
                for each in written
            )
        )
        return EXIT_OK


def _package(path: Path | None) -> Mapping[str, object]:
    if path is None:
        return {}
    try:
        document = read_json_file(path, "the production package")
    except (StrictJsonError, OSError) as error:
        raise Refusal(f"the package {path} cannot be read: {error}") from error
    if not isinstance(document, Mapping):
        raise Refusal(f"the package {path} must hold a JSON object")
    return document


@dataclass(frozen=True)
class _Proposer:
    """What the proposals over the masters of one plan are made from."""

    what: Inspected
    status: PlanStatus
    rows: Sequence[Row]
    package: Mapping[str, object]
    limits: CutinLimits
    notes: list[str]

    def over(self, step: Step) -> list[Offered]:
        """The cut-ins over the standing take of a request; none for a request that is no master."""
        item = self.status.status_of(step.id)
        chosen = None if item is None else item.chosen
        if step.kind != "video" or step.insert is not None or chosen is None:
            return []
        if chosen.entry.state != "verified":
            return []
        for record in chosen.entry.files:
            path, sha = record.get("path"), record.get("sha256")
            if isinstance(path, str) and isinstance(sha, str):
                return self._over_file(step, Path(path), sha)
        return []

    def _over_file(self, step: Step, file: Path, sha: str) -> list[Offered]:
        try:
            scan = read_motion(file, sha)
        except Refusal as error:
            self.notes.append(f"{step.id} is left out: {error}")
            return []
        kept = kept_extent(self.rows, file, sha) or (0.0, scan.duration_s)
        plan, shot = self.status.plan, shot_of(step)
        held = held_spans(plan.steps, shot)
        qc = file_qc(file, sha, self.rows)
        covers = cover_moments(qc.records, kept, held, self.limits)
        lines: list[Line] = lines_over(self.package, shot)
        moments = [
            *action_moments(scan, kept),
            *prop_moments(step, lines, kept[0]),
            *reaction_moments(lines, kept[0], self.limits),
        ]
        # The covers come first and count against the master's room; the rest keep clear of them.
        starts = [start for start, _ in held] + [each.at_s for each in covers]
        taken = worth_an_insert(moments, kept[1] - kept[0], starts, self.limits)
        # A stretch left whole by every insert so far gets one more, past the count and the gap.
        spans = [
            *held,
            *((each.at_s, each.at_s + self._length(each)) for each in [*covers, *taken]),
        ]
        paced = pace_moments(kept[1] - kept[0], spans, kept[0], self.limits)
        found: list[Offered] = []
        for moment in [*covers, *taken, *paced]:
            seconds = self._length(moment)
            cutin = Cutin(_free_id(plan, shot, found), step, shot, moment, seconds)
            built = build_cutin(cutin, self.what.estimator, self.what.schemas)
            if built is None:
                self.notes.append(
                    f"{cutin.id} is not offered: {step.endpoint} has no image-to-video sibling"
                )
                continue
            found.append(Offered(cutin, built))
        return found

    def _length(self, moment: Moment) -> float:
        return moment.seconds or self.limits.insert_seconds


def _free_id(plan: Plan, shot: str, found: Sequence[Offered]) -> str:
    """`<shot>-cut<n>` with the least n that no request of the plan or earlier proposal uses."""
    taken = {each.cutin.id for each in found}
    number = 1
    while (
        f"{shot}-cut{number}" in taken
        or plan.step(f"{shot}-cut{number}") is not None
        or plan.step(f"{shot}-cut{number}-still") is not None
    ):
        number += 1
    return f"{shot}-cut{number}"


def _add_to_file(
    what: Inspected,
    sources: PlanSources,
    path: Path,
    chosen: Sequence[Offered],
    fields: Mapping[str, object],
) -> list[Offered]:
    original = read_plan_file(path)
    edited = copy.deepcopy(original.document)
    requests = requests_of(edited)
    for each in chosen:
        at = position_of(requests, each.cutin.master.id)
        # After the master and any cut-in already put there, so the plan keeps its order.
        while at + 1 < len(requests) and str(requests[at + 1].get("id", "")).startswith(
            f"{each.cutin.shot}-cut"
        ):
            at += 1
        take = copy.deepcopy(each.requests.take)
        take["input"] = {**_input_of(take), **fields}
        requests[at + 1 : at + 1] = [each.requests.still, take]
    bump_contract(edited, INSERT_CONTRACT, "insert")
    problems = new_problems(what, edited, sources)
    if problems:
        raise Refusal(f"the plan would break its check ({problems[0]}), so nothing was written")
    replace_plan_file(original, edited)
    return list(chosen)


def _input_of(request: Mapping[str, object]) -> dict[str, object]:
    body = request["input"]
    assert isinstance(body, dict)
    return body


def _text(offered: Sequence[Offered], plan: Path) -> str:
    if not offered:
        return "no cut-in is proposed: no kept master has a scanned moment that fits an insert\n"
    return (
        "".join(each.line() for each in offered) + _NOTHING_RUNS.replace("PLAN", str(plan)) + "\n"
    )


def _document(offered: Sequence[Offered]) -> str:
    return to_json({"cutins": [each.document() for each in offered]})
