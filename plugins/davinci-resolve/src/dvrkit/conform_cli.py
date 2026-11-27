"""The dvr-conform command line: plan a manifest, show a plan, build an approved plan in Resolve."""

from __future__ import annotations

import argparse
import io
import logging
import os
import shlex
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import json_text
from dvrkit.conform_apply import (
    ApplyRequest,
    ApplyResult,
    ApplySources,
    ConformApplier,
    InputRefused,
    load_plan,
)
from dvrkit.conform_files import Prober
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions
from dvrkit.conform_report import write_new_file
from dvrkit.conform_run import STALE_MODES, shown_path
from dvrkit.dialogs import STUCK_EXIT_CODE
from dvrkit.errors import ResolveError
from dvrkit.film_folder import work_target
from dvrkit.probe import MediaProber
from dvrkit.probe_hold import FreezeReader
from dvrkit.probe_rules import ProbeRules
from dvrkit.report import quoted

LOG = logging.getLogger(__name__)

PROG = "dvr-conform"
PLAN_STEM = "conform_plan"
EXIT_INTERRUPTED = 130
_VERBOSE_HELP = "log every step to stderr"
_JSON_HELP = "print the result as JSON"


@dataclass(frozen=True)
class ConformSources:
    """Everything the command reaches outside itself, passed in so that tests need no Resolve."""

    prober: Prober
    rules: ProbeRules
    apply: ApplySources

    def __post_init__(self) -> None:
        if not isinstance(self.rules, ProbeRules):
            raise ValueError(f"rules must be ProbeRules, got {quoted(self.rules)}")
        if not isinstance(self.apply, ApplySources):
            raise ValueError(f"apply must be ApplySources, got {quoted(self.apply)}")

    @classmethod
    def system(cls) -> ConformSources:
        return cls(MediaProber(holds=FreezeReader()), ProbeRules(), ApplySources.system())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Turns an assembly manifest into a plan (plan), shows a plan (show), and "
        "builds an approved plan as a new timeline in the open Resolve project (apply). apply "
        "takes no backup: run dvr-backup first. Exit status: 0 done, 1 the plan is blocked, a "
        "file changed since it was planned, or the build failed (a failed timeline is renamed "
        f"and kept), 2 the command could not run (apply: nothing was changed), {STUCK_EXIT_CODE} "
        f"a dialog stayed open in Resolve, {EXIT_INTERRUPTED} interrupted.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = "plan a manifest: write the plan file and say what apply would build"
    plan = commands.add_parser("plan", help=summary, description=summary.capitalize() + ".")
    plan.add_argument("--manifest", type=Path, required=True, help="the assembly manifest JSON")
    plan.add_argument(
        "--out",
        type=Path,
        help="the plan file to write (new); left out, a new name in the resolve/ folder of the "
        "film that the manifest names",
    )
    plan.add_argument("--prepared", type=Path, help="the dvr-prepare report made from the manifest")
    plan.add_argument(
        "--stale",
        choices=STALE_MODES,
        default="gap",
        help="a shot marked stale: leave a gap (gap) or use its file (use); default %(default)s",
    )
    plan.add_argument(
        "--shot-markers", action="store_true", help="put a marker at the start of every shot"
    )
    _add_shared(plan)
    summary = "show a plan file as a person reads it before approving it"
    show = commands.add_parser("show", help=summary, description=summary.capitalize() + ".")
    show.add_argument("--plan", type=Path, required=True, help="the plan file")
    _add_shared(show)
    summary = "build the plan as a new timeline in the open project, check it, write a report"
    apply = commands.add_parser("apply", help=summary, description=summary.capitalize() + ".")
    apply.add_argument("--plan", type=Path, required=True, help="the approved plan file")
    apply.add_argument(
        "--project", required=True, help="the project Resolve must have open; no other is touched"
    )
    apply.add_argument(
        "--run",
        required=True,
        help="short run name (letters and digits); the bin is 'dvr RUN', the timeline 'dvr RUN "
        "conform'",
    )
    apply.add_argument(
        "--work-dir",
        type=Path,
        help="an existing folder for the report and the caption file (default: the plan's folder)",
    )
    _add_shared(apply)
    return parser


def _add_shared(parser: argparse.ArgumentParser) -> None:
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )
    parser.add_argument("--json", action="store_true", help=_JSON_HELP)


def _plan_page(args: argparse.Namespace, plan: ConformPlan) -> str:
    return plan.to_json() if args.json else plan.describe()


def _status_of(plan: ConformPlan) -> int:
    return EXIT_FAILED if plan.blocked else 0


def _plan_file(args: argparse.Namespace) -> Path:
    """The plan file: `--out`, else a new name in the resolve/ folder of the manifest's film."""
    if args.out is not None:
        return Path(args.out)
    target = work_target(args.manifest, PLAN_STEM, ".json")
    try:
        target.parent.mkdir(exist_ok=True)
    except OSError as error:
        raise ResolveError(
            f"{shown_path(target.parent)} cannot be made for the plan "
            f"({error.strerror or error}): choose a --out"
        ) from error
    LOG.info("no --out given: the plan goes to %s", target)
    return target


def _plan(args: argparse.Namespace, sources: ConformSources, out: TextIO, err: TextIO) -> int:
    target = _plan_file(args)
    # Checked before the probing, which takes a while, and again by the exclusive create below.
    if os.path.lexists(target):
        raise ResolveError(
            f"{shown_path(target)} already exists and plan never overwrites: choose a new --out"
        )
    planner = ConformPlanner(
        sources.prober, sources.apply.hasher, sources.apply.clock, sources.rules
    )
    plan = planner.plan(args.manifest, PlanOptions(args.prepared, args.stale, args.shot_markers))
    write_new_file(target, plan.to_json())
    err.write(f"{PROG}: plan written to {shlex.quote(str(target))}\n")
    out.write(_plan_page(args, plan))
    return _status_of(plan)


def _show(args: argparse.Namespace, out: TextIO) -> int:
    plan = load_plan(args.plan).plan
    out.write(_plan_page(args, plan))
    return _status_of(plan)


def _stuck_notice(sources: ApplySources, err: TextIO, run: str) -> ApplySources:
    def notice() -> None:
        err.write(
            f"{PROG}: a dialog stays open in Resolve, so this script ends here. Run {run!r} may "
            f"have left a half-built timeline in the bin 'dvr {run}': dismiss the dialog, look "
            "there, and use a new run name. No report was written.\n"
        )
        # The script ends without a clean exit, so the notice must leave the buffer first.
        err.flush()
        sources.on_stuck()

    return replace(sources, on_stuck=notice)


def _apply_page(args: argparse.Namespace, result: ApplyResult) -> str:
    if not args.json:
        return result.report.describe()
    shown = None if result.report_path is None else str(result.report_path)
    payload = {
        **result.report.as_dict(),
        "report_file": shown,
        "report_error": result.report_error,
    }
    return json_text(payload)


def _apply(args: argparse.Namespace, sources: ConformSources, out: TextIO, err: TextIO) -> int:
    work_dir = args.work_dir if args.work_dir is not None else args.plan.parent
    request = ApplyRequest(args.plan, args.project, args.run, work_dir)
    applier = ConformApplier(_stuck_notice(sources.apply, err, args.run))
    try:
        result = applier.apply(request)
    except KeyboardInterrupt:
        err.write(
            f"{PROG}: interrupted: if Resolve was already changed, the bin 'dvr {args.run}' and "
            "its timeline are still there; no report was written\n"
        )
        return EXIT_INTERRUPTED
    out.write(_apply_page(args, result))
    if result.report_path is not None:
        err.write(f"{PROG}: report written to {shlex.quote(str(result.report_path))}\n")
    if result.report_error is not None:
        err.write(f"{PROG}: {result.report_error}\n")
    return 0 if result.succeeded else EXIT_FAILED


def execute(args: argparse.Namespace, sources: ConformSources, out: TextIO, err: TextIO) -> int:
    """Runs one command; `out` gets the page, `err` the reasons and the notices."""
    LOG.info("%s %s", PROG, args.command)
    try:
        if args.command == "plan":
            return _plan(args, sources, out, err)
        if args.command == "show":
            return _show(args, out)
        return _apply(args, sources, out, err)
    except InputRefused as error:
        # The plan or a file it lists is at fault: a failure in the data, not in the call.
        LOG.warning("refused: %s", error)
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    # A ValueError covers a bad option; an OSError a file that cannot be written or read.
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)


def _escape_unencodable(stream: TextIO) -> None:
    # A page quotes a manifest and Resolve; a character the stream cannot encode must not end it.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    _escape_unencodable(sys.stderr)
    return execute(args, ConformSources.system(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
