"""The `falkit plan fill` action: a generated shot that fills a gap after a kept picture."""

from __future__ import annotations

import argparse
import copy
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.estimate import Estimate
from falkit.estimate_core import usd
from falkit.fill_gap import kept_of
from falkit.fill_request import (
    FillSpec,
    asked_seconds,
    fill_endpoint,
    fill_input,
    fill_request,
    frame_marker,
    new_fill_id,
    require_action,
)
from falkit.journal_store import JournalFactory
from falkit.judge_plan_file import bump_contract, read_plan_file, replace_plan_file
from falkit.judge_repoint import position_of, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.models import UnpricedError
from falkit.plan_inspect import Inspected, inspect_plan, new_problems, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_render import check_text
from falkit.plan_sources import PlanSources
from falkit.qc_record import journal_rows
from falkit.report_json import to_json
from falkit.set_fields import SET_HELP, set_field
from falkit.trim_window import shipped_limits

LOG = logging.getLogger(__name__)

# The first generation-plan contract that has `fills`.
FILLS_CONTRACT = "0.11.0"


@dataclass(frozen=True)
class FillAdded:
    """The fill as written, with what it asks of fal and what that costs."""

    request: str
    spec: FillSpec
    after: str
    asked: int
    estimate: Estimate
    notes: tuple[str, ...]


class FillAction:
    name = "fill"
    summary = "add a generated shot that fills a gap after a request's kept picture"
    description = (
        "Add to the plan a video request that fills the gap a trim left after a shot: it is made "
        "from the shot's own request, opens on the last kept frame of its take (continue) or on a "
        "frame of an earlier shot (--cutback), shows the action given, and asks a trim margin on "
        "top of the seconds to cover. It goes right after the shot and is priced here. Nothing is "
        "sent to fal and nothing is paid: `falkit plan next` offers it like any request, and the "
        "take goes through the same judge, gate and trim."
    )

    def __init__(self, sources: PlanSources, journal: JournalFactory) -> None:
        self._sources = sources
        self._journal = journal

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to add it to")
        parser.add_argument(
            "--after",
            required=True,
            metavar="ID",
            help="the video request whose picture runs short",
        )
        parser.add_argument(
            "--seconds",
            required=True,
            type=float,
            metavar="N",
            help="the seconds of the gap the new shot is to cover",
        )
        parser.add_argument(
            "--action",
            required=True,
            metavar="TEXT",
            help="what the new shot shows, up to the moment it ends on",
        )
        parser.add_argument(
            "--cutback",
            metavar="ID",
            help="open on a frame of this earlier video request instead of the last kept frame",
        )
        parser.add_argument(
            "--at", type=float, metavar="SECONDS", help="with --cutback: the second of its take"
        )
        parser.add_argument(
            "--set",
            action="append",
            type=set_field,
            default=[],
            dest="set_fields",
            metavar="FIELD=VALUE",
            help=SET_HELP,
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        what = inspect_plan(args.plan, self._sources)
        if what.review.plan is None or what.review.plan_problems:
            err.write(check_text(what.path, what.review))
            return EXIT_FAILED
        try:
            added = self._add(what, args, err)
        except Refusal as error:
            LOG.warning("fill refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        out.write(to_json(_document(added)) if args.json else _text(added))
        return EXIT_OK

    def _add(self, what: Inspected, args: argparse.Namespace, err: TextIO) -> FillAdded:
        plan = what.review.plan
        if plan is None:
            raise ValueError("the plan could not be read")
        step = self._shot(plan, args.after)
        spec = self._spec(what, plan, step, args, err)
        file = read_plan_file(args.plan)
        document = copy.deepcopy(file.document)
        requests = requests_of(document)
        parent = requests[position_of(requests, step.id)]
        endpoint = fill_endpoint(step, what.estimator.models)
        asked = asked_seconds(step, spec, endpoint, what.schemas, shipped_limits().fill_handle_s)
        new_id = new_fill_id(plan.steps, step)
        request = fill_request(parent, step, new_id, endpoint, spec, asked, what.schemas)
        requests.insert(position_of(requests, step.id) + 1, request)
        notes = [note for note in [bump_contract(document, FILLS_CONTRACT, "fills")] if note]
        problems = new_problems(what, document, self._sources)
        if problems:
            raise Refusal(f"the fill would not pass the plan check: {'; '.join(problems)}")
        try:
            estimate = what.estimator.estimate(
                endpoint, fill_input(step, spec, asked, endpoint, what.schemas)
            )
        except UnpricedError as error:
            raise Refusal(f"the fill cannot be priced: {error}") from error
        replace_plan_file(file, document)
        LOG.info("%s: a fill of %.2f s was added after %s", new_id, spec.seconds, step.id)
        return FillAdded(new_id, spec, step.id, asked, estimate, tuple(notes))

    @staticmethod
    def _shot(plan: Plan, name: str) -> Step:
        step = plan.step(name)
        if step is None:
            raise Refusal(f"the plan has no request {name!r}")
        if step.kind != "video":
            raise Refusal(f"{name} makes {step.kind}; only a take has a picture to fill after")
        if step.fills is not None:
            raise Refusal(f"{name} is a fill itself; fill after the shot's own request")
        return step

    def _spec(
        self, what: Inspected, plan: Plan, step: Step, args: argparse.Namespace, err: TextIO
    ) -> FillSpec:
        if not args.seconds > 0:
            raise Refusal(f"--seconds must be above 0, got {args.seconds:g}")
        action = require_action(args.action)
        fields = dict(args.set_fields)
        if args.cutback is None:
            if args.at is not None:
                raise Refusal("--at goes with --cutback; a continue opens on the last kept frame")
            status = status_of(what, self._sources)
            rows, note = journal_rows(self._journal)
            if note is not None:
                err.write(f"{PROG}: warning: {note}\n")
            kept = kept_of(status, step, rows)
            if kept is None:
                raise Refusal(
                    f"{step.id} has no kept part: a continue opens on the last kept frame of a "
                    "verified take, and none is cut yet"
                )
            return FillSpec("continue", step.id, kept[1], args.seconds, action, fields)
        earlier = plan.step(args.cutback)
        if earlier is None or earlier.kind != "video":
            raise Refusal(
                f"--cutback names {args.cutback!r}, which is no video request of the plan"
            )
        if earlier.index >= step.index:
            raise Refusal(
                f"--cutback {earlier.id} does not come before {step.id}; "
                "a cut-back opens on an earlier shot"
            )
        if args.at is None or args.at < 0:
            raise Refusal("--cutback needs --at, the second of its take, 0 or more")
        return FillSpec("cutback", earlier.id, args.at, args.seconds, action, fields)


def _text(added: FillAdded) -> str:
    spec = added.spec
    opens = (
        f"the last kept frame ({spec.at_s:.2f} s of {spec.source})"
        if spec.kind == "continue"
        else f"{spec.at_s:g} s of {spec.source}"
    )
    lines = [
        f"added {added.request} after {added.after}: a {spec.kind} that opens on {opens}, "
        f"covers {spec.seconds:g} s and asks {added.asked} s with the trim margin",
        f"  from {frame_marker(spec.source, spec.at_s)}; expected "
        f"{usd(added.estimate.expected_usd)}, worst case {usd(added.estimate.worst_case_usd)}",
        "  the plan file holds it now; nothing was sent to fal. `falkit plan next` offers it "
        "when the user says go.",
        *(f"  {note}" for note in added.notes),
    ]
    return "\n".join(lines) + "\n"


def _document(added: FillAdded) -> dict[str, object]:
    spec = added.spec
    return {
        "request": added.request,
        "after": added.after,
        "kind": spec.kind,
        "from": frame_marker(spec.source, spec.at_s),
        "seconds": spec.seconds,
        "asked_s": added.asked,
        "expected_usd": added.estimate.expected_usd,
        "worst_case_usd": added.estimate.worst_case_usd,
        "notes": list(added.notes),
    }
