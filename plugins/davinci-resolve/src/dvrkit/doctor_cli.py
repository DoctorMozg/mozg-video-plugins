"""The dvr-doctor command line: status, preflight, probe-build, watch, recover, launch, weights."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from typing import TextIO

from dvrkit.checks_packages import ModelLook, model_state
from dvrkit.cli import configure_logging, refuse
from dvrkit.doctor import Doctor, Probes
from dvrkit.errors import ResolveError
from dvrkit.traps import is_build_number
from dvrkit.watch import DEFAULT_POLL, DEFAULT_SECONDS, MAX_SECONDS, WatchSettings

PROG = "dvr-doctor"


def _build_number(text: str) -> str:
    if not is_build_number(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a dotted build number such as 21.1.1.10")
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Reads this machine and the running Resolve and says what is wrong; only "
        "recover and launch act: recover on a Resolve that crashed, launch when none runs. "
        "Exit status: 0 nothing failed, 1 a check failed, 2 the command could not run.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every read to stderr")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, summary in (
        ("status", "run every check: machine, Resolve, project, guard settings, backups"),
        ("preflight", "run the checks that must hold before any project is chosen"),
    ):
        command = commands.add_parser(name, help=summary, description=summary)
        command.add_argument("--json", action="store_true", help="print the report as JSON")
    probe = commands.add_parser(
        "probe-build",
        help="list the traps ledger entries that were not verified on this Resolve build",
        description="List the traps ledger entries that were not verified on this Resolve build.",
    )
    probe.add_argument(
        "--build",
        type=_build_number,
        help="a dotted build number; without it Resolve is asked for its own",
    )
    probe.add_argument(
        "--all", action="store_true", help="also list the entries never checked on any build"
    )
    watching = commands.add_parser(
        "watch",
        help="follow Resolve for a while: its dialogs, its process and its log",
        description="Follow Resolve and print what changes. Exit status: 0 no trouble, "
        "1 a dialog stayed open or Resolve went away, 2 the watch could not start.",
    )
    watching.add_argument(
        "--seconds",
        type=float,
        default=DEFAULT_SECONDS,
        help=f"how long to watch, at most {MAX_SECONDS:g} (default {DEFAULT_SECONDS:g})",
    )
    watching.add_argument(
        "--poll",
        type=float,
        default=DEFAULT_POLL,
        help=f"seconds between looks (default {DEFAULT_POLL:g})",
    )
    watching.add_argument(
        "--until-trouble",
        action="store_true",
        help="stop at the first dialog that stays open or Resolve that goes away",
    )
    recovering = commands.add_parser(
        "recover",
        help="start Resolve again after it crashed, and wait until it answers",
        description="Start Resolve after a crash and wait until its scripting answers. It refuses "
        "when Resolve is running, when no recent crash is on record and when Resolve crashed soon "
        "after a start. Exit status: 0 Resolve is back, 1 it was started but is not usable, "
        "2 nothing was started.",
    )
    recovering.add_argument(
        "--project", help="the saved project to open once Resolve answers (default: none)"
    )
    commands.add_parser(
        "launch",
        help="start Resolve when it is not running, and wait until it answers",
        description="Start Resolve under the account's home folder, whatever HOME this session "
        "has, and wait until its scripting answers. A Resolve process or a held port 1144 counts "
        "as running: nothing is started. Exit status: 0 Resolve answers or already runs, 1 it "
        "was started but is not usable, 2 nothing was started.",
    )
    weights = commands.add_parser(
        "weights",
        help="list the pinned models and what the weights cache holds; --fetch fetches one",
        description="List each pinned model, its licence and what the per-user weights cache "
        "holds of it (sizes only; every use checks the sha256). --fetch NAME fetches the missing "
        "files of one model now, which can take many minutes. Exit status: 0 nothing wrong, "
        "1 a file in the cache is not the pinned one, 2 the command could not run.",
    )
    weights.add_argument("--fetch", metavar="NAME", help="fetch the missing files of this model")
    return parser


def execute(args: argparse.Namespace, doctor: Doctor, out: TextIO, err: TextIO) -> int:
    """Runs one parsed command, writing the result to `out` and a refusal to `err`."""
    if args.command == "probe-build":
        return _probe_build(args, doctor, out, err)
    if args.command == "watch":
        return _watch(args, doctor, out, err)
    if args.command == "recover":
        return _recover(args, doctor, out, err)
    if args.command == "launch":
        return _launch(doctor, out, err)
    if args.command == "weights":
        return _weights(args, doctor, out, err)
    report = doctor.status() if args.command == "status" else doctor.preflight()
    out.write((report.as_json() if args.json else report.render()) + "\n")
    return report.exit_code


def _probe_build(args: argparse.Namespace, doctor: Doctor, out: TextIO, err: TextIO) -> int:
    try:
        view = doctor.build_view(args.build)
    # A ValueError covers an unreadable ledger (LedgerError) and a build number classify refuses.
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    out.write(view.render(everything=args.all) + "\n")
    return 0


def _watch(args: argparse.Namespace, doctor: Doctor, out: TextIO, err: TextIO) -> int:
    try:
        settings = WatchSettings(args.seconds, args.poll, args.until_trouble)
        outcome = doctor.watch(settings, _emitter(out))
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    return outcome.exit_code


def _recover(args: argparse.Namespace, doctor: Doctor, out: TextIO, err: TextIO) -> int:
    try:
        result = doctor.recover(args.project, _emitter(out))
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    return result.exit_code


def _launch(doctor: Doctor, out: TextIO, err: TextIO) -> int:
    try:
        result = doctor.launch(_emitter(out))
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    return 0 if result is None else result.exit_code


def _weights(args: argparse.Namespace, doctor: Doctor, out: TextIO, err: TextIO) -> int:
    try:
        if args.fetch is not None:
            folder = doctor.fetch(args.fetch)
            out.write(f"{args.fetch}: present in {folder}\n")
            return 0
        looks = doctor.weights()
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.writelines(_model_line(look) for look in looks)
    return 1 if any(not _sound(look) for look in looks) else 0


def _sound(look: ModelLook) -> bool:
    return all(file.state in ("present", "absent") for file in look.files)


def _model_line(look: ModelLook) -> str:
    model = look.model
    size = f"{model.total_bytes / 1e9:.2f} GB"
    folder = look.files[0].path.parent
    return (
        f"{model.name}: {model_state(look)}, {size} in {folder}; {model.licence} "
        f"({model.licence_url}); for {model.use}\n"
    )


def _emitter(out: TextIO) -> Callable[[str], None]:
    # Each line is flushed because the reader (a monitor, a pipe) follows the output as it grows.
    def emit(line: str) -> None:
        out.write(line + "\n")
        out.flush()

    return emit


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    return execute(args, Doctor(Probes.system()), sys.stdout, sys.stderr)
