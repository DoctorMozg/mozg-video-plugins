"""The dvr-prepare command line: plans what media needs for Resolve, then makes the copies."""

from __future__ import annotations

import argparse
import io
import json
import logging
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.commands import BytesRunner
from dvrkit.errors import ResolveError
from dvrkit.film_folder import work_target
from dvrkit.prepare_apply import Applier
from dvrkit.prepare_estimate import describe_size
from dvrkit.prepare_ffmpeg import Converter, FfmpegConverter
from dvrkit.prepare_io import Hasher, PrepareInputError, Prober, Sha256Hasher, free_bytes
from dvrkit.prepare_model import REPORT_NAME, SILENCES, Plan, PlanItem, shown
from dvrkit.prepare_plan import (
    Planner,
    PlanSettings,
    blockers,
    load_saved_plan,
    plan_differences,
)
from dvrkit.prepare_reel import REEL_STEM, REEL_SUFFIX, ReelPlanner, reel_text, write_reel
from dvrkit.prepare_report import PrepareReport, ReportItem
from dvrkit.prepare_select import Selection, select_files, select_folder, select_manifest
from dvrkit.probe import MediaProber
from dvrkit.probe_hold import FreezeReader

logger = logging.getLogger("dvrkit.prepare_cli")

PROG = "dvr-prepare"
PREPARED_STEM = "prepared"
EXAMPLES = """\
examples:
  dvr-prepare plan --manifest assembly.json
  dvr-prepare plan --manifest assembly.json --out prepared
  dvr-prepare apply --manifest assembly.json --out prepared --plan plan.json
  dvr-prepare apply --folder plates --out prepared --silence leave --json
  dvr-prepare reel assembly.json --out reel_round2.mp4
"""
_GIB = re.compile(r"[0-9]{1,6}(?:\.[0-9]{1,6})?")
_VERBOSE_HELP = "log every step to stderr"


@dataclass(frozen=True)
class Tools:
    """The collaborators of a run, so that a test can put fakes in their place."""

    prober: Prober
    hasher: Hasher
    converter: Converter
    free: Callable[[Path], int | None] = free_bytes
    clock: Callable[[], float] = time.time
    run: BytesRunner = subprocess.run


def real_tools() -> Tools:
    return Tools(MediaProber(holds=FreezeReader()), Sha256Hasher(), FfmpegConverter())


def _gib(text: str) -> float:
    if _GIB.fullmatch(text) is None:
        raise argparse.ArgumentTypeError(f"expected a number of GiB such as 2 or 0.5, got {text!r}")
    return float(text)


def _add_run_options(parser: argparse.ArgumentParser) -> None:
    chosen = parser.add_mutually_exclusive_group(required=True)
    chosen.add_argument(
        "--manifest",
        type=Path,
        metavar="MANIFEST",
        help="prepare the files of this assembly manifest, checked first; relative paths start "
        "at media_root, else at the folder of the manifest",
    )
    chosen.add_argument(
        "--files", nargs="+", type=Path, metavar="FILE", help="prepare these media files"
    )
    chosen.add_argument(
        "--folder",
        type=Path,
        metavar="DIR",
        help="prepare the media files directly in this folder",
    )
    parser.add_argument(
        "--out",
        type=Path,
        metavar="DIR",
        help="where the prepared files go; with --manifest, left out, a new folder in the "
        "resolve/ folder of the film that the manifest names",
    )
    parser.add_argument(
        "--silence",
        choices=SILENCES,
        default="add",
        help="a clip without sound: 'add' gives it silence as long as its picture (the "
        "default), 'leave' keeps it as it is",
    )
    parser.add_argument(
        "--min-free-gib",
        type=_gib,
        default=2.0,
        metavar="GIB",
        help="refuse to start when less than this is left free after the copies (default 2)",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Makes media safe for DaVinci Resolve before import: AAC and other sound "
        "becomes 24-bit PCM at the project rate, a clip without sound gets silence, a drifting "
        "frame rate becomes constant. Originals are never touched. Exit status: 0 done and "
        "nothing failed, 1 a file was refused or failed, or the run could not start, 2 the "
        "command could not run. 'reel' cuts every shot of a manifest into one MP4 to watch.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = "decide what each file needs and check the room; nothing is written"
    plan = commands.add_parser("plan", help=summary, description=summary.capitalize() + ".")
    _add_run_options(plan)
    summary = "make the copies and write prepare_report.json beside them"
    apply = commands.add_parser("apply", help=summary, description=summary.capitalize() + ".")
    _add_run_options(apply)
    apply.add_argument(
        "--plan",
        type=Path,
        metavar="PLAN",
        help="a plan saved with 'plan --json'; the run starts only if planning again gives the "
        "same files, hashes and decisions",
    )
    summary = "cut the round reel: every shot in story order, the song under it, no Resolve"
    reel = commands.add_parser("reel", help=summary, description=summary.capitalize() + ".")
    reel.add_argument("manifest", type=Path, metavar="MANIFEST", help="the assembly manifest")
    reel.add_argument(
        "--out",
        type=Path,
        metavar="FILE",
        help="the new .mp4; left out, a new name in the resolve/ folder of the film that the "
        "manifest names",
    )
    reel.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )
    return parser


def _select(args: argparse.Namespace) -> Selection:
    if args.manifest is not None:
        return select_manifest(args.manifest)
    if args.files is not None:
        return select_files(args.files)
    return select_folder(args.folder)


def _default_target(manifest: Path, stem: str, going: str, err: TextIO, suffix: str = "") -> Path:
    """A new name in the film folder of the manifest, said on `err` as `going` to it."""
    target = work_target(manifest, stem, suffix)
    logger.info("no --out given: %s to %s", going, target)
    err.write(f"{PROG}: no --out given, so {going} to {shlex.quote(str(target))}\n")
    return target


def _out_folder(args: argparse.Namespace, err: TextIO) -> Path:
    """The folder for the copies: `--out`, else a new one in the film folder of the manifest."""
    if args.out is not None:
        return Path(args.out)
    if args.manifest is None:
        raise PrepareInputError("--out is needed with --files or --folder: no film folder is named")
    return _default_target(args.manifest, PREPARED_STEM, "the copies go", err)


def _reel(args: argparse.Namespace, tools: Tools, out: TextIO, err: TextIO) -> int:
    """Cuts the reel; a manifest that fails its checks, a taken name or a failed cut is status 1,
    and a manifest that cannot be read is status 2, as for plan and apply."""
    if args.out is not None:
        target = Path(args.out).absolute()
    else:
        target = _default_target(args.manifest, REEL_STEM, "the reel goes", err, REEL_SUFFIX)
    selection = select_manifest(args.manifest)
    try:
        reel = ReelPlanner(tools.prober).plan(selection)
        write_reel(reel, target, tools.run)
    except ResolveError as error:
        logger.warning("no reel: %s", error)
        err.write(f"{PROG}: no reel: {error}\n")
        return EXIT_FAILED
    out.write(reel_text(reel, target))
    return 0


def _plan(args: argparse.Namespace, out_folder: Path, tools: Tools) -> Plan:
    settings = PlanSettings(out_folder.resolve(), args.silence, args.min_free_gib)
    planner = Planner(tools.prober, tools.hasher, tools.free, tools.clock)
    return planner.plan(_select(args), settings)


def _plan_line(item: PlanItem) -> str:
    head = f"{item.kind} {shown(item.key)}:"
    if item.outcome == "refused":
        return f"{head} refused: {item.reason}"
    if item.outcome == "unchanged":
        return f"{head} unchanged"
    if item.shares is not None:
        return f"{head} prepare, uses the file of {shown(item.shares)}"
    target = shown(item.target.name) if item.target is not None else "?"
    codes = ", ".join(action.code for action in item.actions)
    return f"{head} prepare -> {target} ({codes}; about {describe_size(item.estimated_bytes)})"


def _warnings(item: PlanItem) -> list[str]:
    # A warning an action fixes is the action's reason, so it is not said twice.
    fixed = {reason for action in item.actions for reason in action.reasons}
    return [
        f"  warn {each.code}: {each.message}"
        for each in item.findings
        if each.level == "warn" and each.code not in fixed
    ]


def _nothing_to_prepare(statuses: Sequence[str]) -> list[str]:
    if not statuses:
        return ["nothing to prepare: no media files were selected"]
    if all(each == "unchanged" for each in statuses):
        return ["nothing to prepare: every file is fine as it is"]
    return []


def _plan_text(plan: Plan) -> str:
    lines: list[str] = []
    for item in plan.items:
        lines += [_plan_line(item), *_warnings(item)]
    lines += [f"skipped {shown(each.key)}: {each.reason}" for each in plan.skipped]
    lines += [f"cannot start: {each}" for each in blockers(plan)]
    lines += _nothing_to_prepare([each.outcome for each in plan.items])
    counts = ", ".join(f"{number} {name}" for name, number in plan.counts().items())
    free = "unknown" if plan.disk.free_bytes is None else describe_size(plan.disk.free_bytes)
    needed = describe_size(plan.disk.needed_bytes)
    lines.append(f"plan: {counts}; {needed} to write, {free} free in {shown(plan.out)}")
    return "\n".join(lines) + "\n"


def _report_line(item: ReportItem) -> str:
    head = f"{item.kind} {shown(item.key)}: {item.status}"
    if item.status == "prepared" and item.prepared is not None:
        return f"{head} -> {shown(item.prepared)}"
    if item.reason is not None:
        return f"{head}: {item.reason}"
    return head


def _report_text(report: PrepareReport) -> str:
    lines = [_report_line(each) for each in report.items]
    lines += [f"skipped {shown(each.key)}: {each.reason}" for each in report.skipped]
    counts = ", ".join(f"{number} {name}" for name, number in report.counts().items())
    lines += _nothing_to_prepare([each.status for each in report.items])
    lines.append(f"report: {shown(report.out / REPORT_NAME)}")
    lines.append(counts)
    return "\n".join(lines) + "\n"


def _json(document: object) -> str:
    return json.dumps(document, indent=2) + "\n"


def _show_plan(plan: Plan, args: argparse.Namespace, out: TextIO) -> None:
    out.write(_json(plan.as_dict()) if args.json else _plan_text(plan))


def _stoppers(args: argparse.Namespace, plan: Plan) -> list[str]:
    found = blockers(plan)
    if args.plan is not None:
        saved = load_saved_plan(args.plan)
        found += [
            f"the saved plan {shown(args.plan)} differs from this run: {each}"
            for each in plan_differences(saved, plan)
        ]
    return found


def _apply(args: argparse.Namespace, plan: Plan, tools: Tools, out: TextIO, err: TextIO) -> int:
    stoppers = _stoppers(args, plan)
    if stoppers:
        logger.warning("not started: %d problem(s)", len(stoppers))
        _show_plan(plan, args, out)
        err.write(f"{PROG}: not started:\n" + "".join(f"  {each}\n" for each in stoppers))
        return EXIT_FAILED
    logger.info("applying %d item(s) into %s", len(plan.items), plan.out)
    report = Applier(tools.prober, tools.hasher, tools.converter, tools.clock).apply(plan)
    out.write(_json(report.as_dict()) if args.json else _report_text(report))
    return 0 if report.ok else EXIT_FAILED


def execute(args: argparse.Namespace, out: TextIO, err: TextIO, tools: Tools | None = None) -> int:
    """Plans or applies; `err` gets the reason when the command could not run or did not start."""
    tools = real_tools() if tools is None else tools
    try:
        if args.command == "reel":
            return _reel(args, tools, out, err)
        plan = _plan(args, _out_folder(args, err), tools)
        if args.command == "apply":
            return _apply(args, plan, tools, out, err)
        _show_plan(plan, args, out)
        return 0 if plan.ok else EXIT_FAILED
    except (ResolveError, ValueError, OSError) as error:
        logger.warning("the command cannot run: %s", error)
        return refuse(PROG, err, error)


def _escape_unencodable(stream: TextIO) -> None:
    # A path is quoted in the result, and a character the stream cannot encode must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
