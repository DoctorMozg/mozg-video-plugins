"""The dvr-render command line: plans, runs and follows the render of one timeline to a master."""

from __future__ import annotations

import argparse
import io
import json
import logging
import shlex
import shutil
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from dvrkit.cli import EXIT_FAILED, EXIT_USAGE, configure_logging, refuse
from dvrkit.deliver import VERTICAL_1080X1920_30, MediaFacts
from dvrkit.deliver_run import Deliverer
from dvrkit.dialogs import DialogProbe, X11DialogProbe, end_script
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.host import SystemHost
from dvrkit.optional import require_package
from dvrkit.probe_rules import QcFinding
from dvrkit.readings import Read, Silent, Unread, attempt, attempt_within
from dvrkit.render_facts import shown
from dvrkit.render_plan import (
    DEFAULT_MIN_FREE_GIB,
    Planner,
    PlanRequest,
    PlanSources,
    RenderPlan,
)
from dvrkit.render_reader import SessionReader
from dvrkit.render_review import ReviewOutcome, make_review
from dvrkit.render_run import (
    WATCH_INTERVAL_S,
    MasterRun,
    PictureJudge,
    ReportError,
    RunOutcome,
    SoundJudge,
    write_report,
)
from dvrkit.render_status import READ_LIMIT_S, StatusReader, StatusSources
from dvrkit.render_view import (
    outcome_lines,
    outcome_payload,
    plan_lines,
    plan_payload,
    review_lines,
    review_payload,
    status_lines,
    status_payload,
)
from dvrkit.renders import DEFAULT_TIMEOUT_S
from dvrkit.session import ResolveSession, connect_resolve

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

LOG = logging.getLogger(__name__)

PROG = "dvr-render"
# The wrapper's own limit is above this, so a render that runs long ends here with a reason.
MAX_TIMEOUT_S = 3600.0
EXIT_INTERRUPTED = 130
_VERBOSE_HELP = "log every step to stderr"
NUMPY_PURPOSE = "the master sound check of dvr-render run"
CUTS_PURPOSE = "the cut check of dvr-render run --plan"


def load_sound(manifest: Path | None, plan: Path | None) -> SoundJudge:
    """The sound check of a run, loaded before anything renders so a missing numpy stops it."""
    require_package("numpy", NUMPY_PURPOSE)
    # Imported here, so that plan, status and review run without numpy.
    from dvrkit.render_sound import load_sound_check

    return load_sound_check(manifest, plan)


def load_cuts(plan: Path, no_grade: bool) -> PictureJudge:
    """The cut checks of a run with a conform plan, frames then colour, loaded before anything
    renders."""
    require_package("numpy", CUTS_PURPOSE)
    # Imported here, so that plan, status and review run without numpy.
    from dvrkit.cut_colour import load_cut_colour
    from dvrkit.cut_frames import load_cut_frames

    frames, colour = load_cut_frames(plan, no_grade), load_cut_colour(plan)

    def judge(path: Path, facts: MediaFacts) -> list[QcFinding]:
        return [*frames(path, facts), *colour(path, facts)]

    return judge


@dataclass(frozen=True)
class RenderSources:
    """Everything the command reads or calls, passed in so that tests need no Resolve."""

    connect: Callable[[], Resolve]
    dialogs: DialogProbe
    config: Callable[[], GuardConfig]
    free_bytes: Callable[[Path], int]
    probe: Callable[[Path], MediaFacts]
    which: Callable[[str], str | None]
    clock: Callable[[], float]
    # Called when a dialog stays open: the script ends there, as its blocked call never returns.
    end: Callable[[], None] = end_script
    read_limit_s: float = READ_LIMIT_S
    watch_s: float = WATCH_INTERVAL_S
    # Needs no Resolve: ffmpeg encodes, gst-discoverer-1.0 and the loudness meter check.
    review: Callable[[Path], ReviewOutcome] = make_review
    # Turns --manifest and --plan into the sound check of a run; None leaves the sound unjudged.
    sound: Callable[[Path | None, Path | None], SoundJudge] | None = None
    # Turns --plan and --no-grade into the cut check of a run; None leaves the cuts unjudged.
    cuts: Callable[[Path, bool], PictureJudge] | None = None

    @classmethod
    def system(cls) -> RenderSources:
        return cls(
            connect=connect_resolve,
            dialogs=X11DialogProbe(),
            config=load_config,
            free_bytes=SystemHost().free_bytes,
            probe=Deliverer(VERTICAL_1080X1920_30).probe,
            which=shutil.which,
            clock=time.time,
            sound=load_sound,
            cuts=load_cuts,
        )


def _timeout(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from error
    # Negated, so that NaN, for which every comparison is false, is refused as well.
    if not 0 < seconds <= MAX_TIMEOUT_S:
        raise argparse.ArgumentTypeError(
            f"must be above 0 and at most {MAX_TIMEOUT_S:g} seconds, got {text!r}"
        )
    return seconds


def _add_shared(parser: argparse.ArgumentParser) -> None:
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _add_job(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("timeline", help="the name of the timeline to render, as Resolve shows it")
    parser.add_argument(
        "--name",
        help="the file name without extension: letters, digits, '_' and '-' "
        "(default: the timeline name and the time)",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        help="an existing folder under a Media Storage volume, inside the render roots of the "
        "config (default: the first render root under a volume)",
    )
    parser.add_argument(
        "--range",
        dest="frame_range",
        metavar="IN-OUT",
        help="render only this part: frames from the timeline start (48-96) or the timecodes "
        "Resolve shows (01:00:02:00-01:00:04:00); OUT is the first frame left out. The file "
        "name, given or default, then ends in _r<first>-<end> (UNTESTED on a live Resolve)",
    )
    parser.add_argument(
        "--min-free-gib",
        type=float,
        default=DEFAULT_MIN_FREE_GIB,
        help="space that must stay free after the master (default %(default)s)",
    )
    _add_shared(parser)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Renders one timeline of the open project to a ProRes 422 HQ master with "
        "24-bit 48 kHz PCM sound in a new file, and checks the file against the timeline. Exit "
        "status: 0 nothing failed, 1 the run or a check of the master failed (the file is "
        "kept), 2 the command could not run (nothing was rendered), 86 a dialog stayed open "
        "in Resolve, 130 interrupted (Resolve may still be rendering: see status). `review` "
        "makes an H.264/AAC copy of a master for listening, without Resolve.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = "read Resolve and the disk and say what a run would do, without changing anything"
    plan = commands.add_parser("plan", help=summary, description=summary.capitalize() + ".")
    _add_job(plan)
    summary = "render the timeline, then check the file and write <master>.render.json"
    run = commands.add_parser("run", help=summary, description=summary.capitalize() + ".")
    _add_job(run)
    run.add_argument(
        "--timeout",
        type=_timeout,
        default=DEFAULT_TIMEOUT_S,
        metavar="SECONDS",
        help=f"seconds to wait for the render (default %(default)s, at most {MAX_TIMEOUT_S:g})",
    )
    run.add_argument(
        "--manifest",
        type=Path,
        help="the manifest the timeline was conformed from: the stereo of each stereo stem is "
        "then judged in its window (without it, clipping and silence over the whole master)",
    )
    run.add_argument(
        "--plan",
        dest="conform_plan",
        type=Path,
        help="the conform plan the timeline was built from: its sound items are read live at "
        "the plan's places before the render and summed from their files after it, and the "
        "master is compared with that mix (mix_residual); each side of each cut is compared by "
        "PSNR with the frame the plan puts there and the frames of its take around it "
        "(cut_off_by_frames, cut_black, cut_frozen, cut_not_judged); and the grade of the last "
        "0.5 s before each cut inside a scene and each continuity_from joint, the master over the "
        "frames of its take, is compared with that of the first 0.5 s after it (cut_colour_jump "
        "when the balance of R, G and B moves over 5 %% or the median luma over 5 code values, "
        "cut_colour_not_judged), and a shot off the key shot of its scene, else its longest "
        "shot, gets a CDL slope toward it (cut_colour_cdl, cut_colour_no_cdl). Reported only; the "
        "limits are measured on one film at most, UNTESTED beyond it",
    )
    run.add_argument(
        "--no-grade",
        action="store_true",
        help="with --plan: no grade is intended, so a cut side that scores under 35 dB against "
        "its planned frame is a colour change (cut_colour_changed, UNTESTED)",
    )
    summary = "show the render queue and, with --file, the file being written"
    status = commands.add_parser("status", help=summary, description=summary.capitalize() + ".")
    status.add_argument("--file", type=Path, help="a master to look at: its size, age and facts")
    _add_shared(status)
    summary = "make <master>_review.mp4 (H.264, AAC 256 kb/s) and check it plays with sound"
    review = commands.add_parser("review", help=summary, description=summary.capitalize() + ".")
    review.add_argument("master", type=Path, help="the master file, as an absolute path")
    _add_shared(review)
    return parser


def _page(args: argparse.Namespace, lines: list[str], payload: Mapping[str, object]) -> str:
    if args.json:
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    return "\n".join(lines) + "\n"


def _refuse_behind_a_dialog(dialogs: DialogProbe, needs_look: bool) -> None:
    looked = attempt("the dialog check", dialogs.is_open)
    if isinstance(looked, Unread):
        if needs_look:
            raise ResolveError(
                f"cannot look for a dialog in Resolve ({looked.problem}): a render must not "
                "start blind, so nothing was rendered"
            )
        LOG.warning("going on without the dialog check: %s", looked.problem)
    elif looked.value:
        raise ResolveError(
            "a dialog is open in Resolve and would freeze every call: dismiss it, then run again"
        )


def _read_plan(
    request: PlanRequest, sources: RenderSources, config: GuardConfig
) -> tuple[Resolve, RenderPlan]:
    def read() -> tuple[Resolve, RenderPlan]:
        resolve = sources.connect()
        planning = PlanSources(
            reader=SessionReader(resolve),
            config=config,
            free_bytes=sources.free_bytes,
            which=sources.which,
            clock=sources.clock,
        )
        return resolve, Planner(planning).plan(request)

    reading = attempt_within("the plan", sources.read_limit_s, read)
    if isinstance(reading, Read):
        return reading.value
    if isinstance(reading, Silent):
        raise ResolveError(
            f"Resolve gave no answer within {sources.read_limit_s:g} s: a dialog may be "
            "blocking it; dismiss it and run again"
        )
    raise ResolveError(reading.problem)


def _request(args: argparse.Namespace) -> PlanRequest:
    return PlanRequest(args.timeline, args.name, args.dir, args.min_free_gib, args.frame_range)


def _plan(args: argparse.Namespace, sources: RenderSources, out: TextIO) -> int:
    request, config = _request(args), sources.config()
    _refuse_behind_a_dialog(sources.dialogs, needs_look=False)
    _, plan = _read_plan(request, sources, config)
    out.write(_page(args, plan_lines(plan), plan_payload(plan)))
    return EXIT_FAILED if plan.failed else 0


def _record(outcome: RunOutcome) -> tuple[RunOutcome, bool]:
    """Writes the report next to the master; a report that cannot be written fails the run."""
    try:
        write_report(outcome.plan.report, outcome_payload(outcome))
    except ReportError as error:
        LOG.error("no report was written: %s", error)
        finding = QcFinding("fail", "report_unwritten", str(error))
        return replace(outcome, findings=(*outcome.findings, finding)), False
    LOG.info("wrote the report %s", outcome.plan.report)
    return outcome, True


def _stuck_notice(sources: RenderSources, err: TextIO, target: Path) -> Callable[[], None]:
    def notice() -> None:
        err.write(
            f"{PROG}: a dialog stays open in Resolve, so this script ends here. The render to "
            f"{shlex.quote(str(target))} may be running or blocked: dismiss the dialog, then "
            f"run `{PROG} status --file {shlex.quote(str(target))}`. No report was written.\n"
        )
        # The script ends without a clean exit, so the notice must leave the buffer first.
        err.flush()
        sources.end()

    return notice


def _run(args: argparse.Namespace, sources: RenderSources, out: TextIO, err: TextIO) -> int:
    request, config = _request(args), sources.config()
    if args.no_grade and args.conform_plan is None:
        raise ValueError("--no-grade needs --plan: it is read at the cuts the plan gives")
    if args.frame_range is not None and (
        args.conform_plan is not None or args.manifest is not None
    ):
        raise ValueError(
            "--range cannot go with --plan or --manifest: their sound and cut checks read the "
            "whole timeline, so they would misjudge a part"
        )
    # A manifest, a plan or a package that is not there refuses the run before Resolve is asked.
    sound = None if sources.sound is None else sources.sound(args.manifest, args.conform_plan)
    cuts = None
    if sources.cuts is not None and args.conform_plan is not None:
        cuts = sources.cuts(args.conform_plan, args.no_grade)
    _refuse_behind_a_dialog(sources.dialogs, needs_look=True)
    resolve, plan = _read_plan(request, sources, config)
    if plan.failed:
        LOG.warning("not rendering %r: the plan has a failing finding", plan.timeline.name)
        out.write(_page(args, plan_lines(plan), plan_payload(plan)))
        err.write(f"{PROG}: not run: the plan has failing findings, so nothing was changed\n")
        return EXIT_USAGE
    session = ResolveSession(resolve, plan.project, dialogs=sources.dialogs)
    notice = _stuck_notice(sources, err, plan.target)
    runner = MasterRun(session, sources.probe, notice, sources.watch_s, sound, cuts)
    err.write(
        f"{PROG}: rendering timeline {shown(plan.timeline.name)} to {plan.target} "
        f"(up to {args.timeout:g} s)\n"
    )
    try:
        outcome = runner.run(plan, args.timeout)
    except KeyboardInterrupt:
        err.write(
            f"{PROG}: interrupted: Resolve may still be rendering {shlex.quote(str(plan.target))};"
            f" run `{PROG} status --file {shlex.quote(str(plan.target))}` to follow it\n"
        )
        return EXIT_INTERRUPTED
    outcome, written = _record(outcome)
    out.write(_page(args, outcome_lines(outcome, written), outcome_payload(outcome)))
    return EXIT_FAILED if outcome.failed else 0


def _status(args: argparse.Namespace, sources: RenderSources, out: TextIO) -> int:
    reading = StatusSources(
        connect=sources.connect,
        dialogs=sources.dialogs,
        probe=sources.probe,
        which=sources.which,
        clock=sources.clock,
        read_limit_s=sources.read_limit_s,
    )
    view = StatusReader(reading).read(args.file)
    out.write(_page(args, status_lines(view), status_payload(view)))
    return EXIT_USAGE if view.failed else 0


def _review(args: argparse.Namespace, sources: RenderSources, out: TextIO) -> int:
    outcome = sources.review(args.master)
    out.write(_page(args, review_lines(outcome), review_payload(outcome)))
    return EXIT_FAILED if outcome.failed else 0


def execute(args: argparse.Namespace, sources: RenderSources, out: TextIO, err: TextIO) -> int:
    """Runs one command; `out` gets the page, `err` the reasons and the progress."""
    LOG.info("%s %s", PROG, args.command)
    try:
        if args.command == "plan":
            return _plan(args, sources, out)
        if args.command == "run":
            return _run(args, sources, out, err)
        if args.command == "review":
            return _review(args, sources, out)
        return _status(args, sources, out)
    # A ValueError covers a bad option, a broken config file and a project that cannot be bound.
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)


def _escape_unencodable(stream: TextIO) -> None:
    # A page quotes Resolve and a file, and a character the stream cannot encode must not end it.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    _escape_unencodable(sys.stderr)
    return execute(args, RenderSources.system(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
