"""The dvr-tracks command line: `plan` reads the audio tracks of a timeline and says what a retype
to another layout would move and what it does to each clip's level; `apply` carries it out on a
copy of the timeline and prints its record. Resolve has no call that sets a track's type."""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dvrkit.backup_gate import BackupGate, describe_age
from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import escape_unencodable, json_text
from dvrkit.dialogs import STUCK_EXIT_CODE, dialog_watchdog, end_script
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.probe import MediaProber, ProbeError
from dvrkit.session import ResolveSession
from dvrkit.stage import Connector
from dvrkit.track_retype import ChannelsOf, RetypePlan
from dvrkit.track_retype_apply import (
    RetypeApplier,
    RetypeFailed,
    RetypeRefused,
    RetypeRequest,
    RetypeResult,
)

LOG = logging.getLogger(__name__)

PROG = "dvr-tracks"
EXIT_INTERRUPTED = 130
COPY_SUFFIX = " retyped"
_TRACK = re.compile(r"A([1-9][0-9]*)=(mono|stereo)")


@dataclass(frozen=True)
class TrackSources:
    """What dvr-tracks reaches outside itself, handed in so that tests can replace each part."""

    connect: Connector
    config: Callable[[], GuardConfig]
    clock: Callable[[], float]
    on_stuck: Callable[[], None]
    watch_s: float
    channels_of: ChannelsOf

    @classmethod
    def system(cls) -> TrackSources:
        return cls(ResolveSession.connect, load_config, time.time, end_script, 1.0, probed_channels)


def probed_channels(path: str) -> int | None:
    """The channel count of a file's first sound, None when ffprobe cannot tell."""
    try:
        audio = MediaProber().probe(Path(path)).audio
    except ProbeError as error:
        LOG.warning("the channels of %s are unknown: %s", path, error)
        return None
    return None if audio is None else audio.channels


def track_change(text: str) -> tuple[int, str]:
    """`A2=stereo` as (2, "stereo")."""
    found = _TRACK.fullmatch(text.strip())
    if found is None:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not an audio track and a layout, such as A2=stereo or A3=mono"
        )
    return int(found[1]), found[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Changes the layout of audio tracks, which Resolve's API cannot set: plan "
        "reads the timeline and names every clip that would move and its level change; apply "
        "duplicates the timeline, rebuilds every audio track from the lowest asked one up after "
        "the last, appends each clip again with its volume, pan, pitch and fades, switches the "
        "old clips off, saves and audits; it needs a fresh backup (dvr-backup). The old tracks "
        "are removed by hand. Exit status: 0 done, 1 plan found a refusal, or apply changed the "
        "copy and then a step failed or the audit found a problem, 2 the command could not run "
        f"(apply: nothing was changed), {STUCK_EXIT_CODE} a dialog stayed open in Resolve, "
        f"{EXIT_INTERRUPTED} interrupted.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, summary in (
        ("plan", "say what a retype would move and how each clip's level changes"),
        ("apply", "retype the tracks on a copy of the timeline and print its record"),
    ):
        command = commands.add_parser(name, help=summary, description=summary.capitalize() + ".")
        command.add_argument(
            "--project", required=True, help="the project that must be open, as Resolve names it"
        )
        command.add_argument("--timeline", required=True, help="the timeline, as Resolve names it")
        command.add_argument(
            "--track",
            required=True,
            action="append",
            type=track_change,
            metavar="A2=stereo",
            help="an audio track and the layout it should have, mono or stereo; repeatable",
        )
        command.add_argument(
            "--copy", help=f"the name of the copy; by default the timeline's with {COPY_SUFFIX!r}"
        )
        command.add_argument("--json", action="store_true", help="print JSON instead of text")
    return parser


def _request(args: argparse.Namespace) -> RetypeRequest:
    asked: dict[int, str] = {}
    for track, layout in args.track:
        if track in asked:
            raise ValueError(f"A{track} is asked twice")
        asked[track] = layout
    copy = args.copy if args.copy is not None else f"{args.timeline}{COPY_SUFFIX}"
    return RetypeRequest(args.project, args.timeline, copy, asked)


def _plan_page(request: RetypeRequest, plan: RetypePlan) -> str:
    lines = [f"Retype of timeline {request.timeline!r} on a copy named {request.copy!r}:"]
    lines += [
        f"  A{move.track} ({move.before}) becomes A{move.to} ({move.after})" for move in plan.tracks
    ]
    lines += [f"  {moved.item.label} -> {moved.to_label}: {moved.level}" for moved in plan.items]
    if plan.refusals:
        lines.append(f"Refused, nothing would be changed: {len(plan.refusals)}")
        lines += [f"  {refusal}" for refusal in plan.refusals]
    else:
        removed = ", ".join(f"A{track}" for track in plan.remove)
        lines.append(
            f"After apply, remove {removed} of the copy by hand (right-click, Delete Track)"
        )
    lines += [f"UNTESTED: {note}" for note in plan.notes]
    return "\n".join(lines) + "\n"


def _plan_json(request: RetypeRequest, plan: RetypePlan) -> str:
    return json_text(
        {
            "project": request.project,
            "timeline": request.timeline,
            "copy": request.copy,
            "tracks": [
                {"track": move.track, "to": move.to, "before": move.before, "after": move.after}
                for move in plan.tracks
            ],
            "items": {
                moved.item.label: {"to": moved.to_label, "level": moved.level}
                for moved in plan.items
            },
            "refusals": list(plan.refusals),
            "remove": [f"A{track}" for track in plan.remove],
            "untested": list(plan.notes),
        }
    )


def _apply_page(result: RetypeResult) -> str:
    request, plan = result.request, result.plan
    lines = [f"Retyped on {request.copy!r}, made from {request.timeline!r}:"]
    lines += [
        f"  A{move.track} ({move.before}) is now A{move.to} ({move.after})" for move in plan.tracks
    ]
    lines += [f"  {moved.item.label} -> {moved.to_label}: {moved.level}" for moved in plan.items]
    removed = ", ".join(f"A{track}" for track in plan.remove)
    lines.append(
        f"Next: remove {removed} of {request.copy!r} by hand (right-click the track header, "
        "Delete Track), then run dvr-mix plan again"
    )
    lines += [f"UNTESTED: {note}" for note in result.untested]
    if result.problems:
        lines.append(f"Problems after the save: {len(result.problems)}")
        lines += [f"  {problem}" for problem in result.problems]
    return "\n".join(lines) + "\n"


def _fresh_backup(sources: TrackSources) -> None:
    config = sources.config()
    status = BackupGate(config.backup_dir, config.backup_max_age, sources.clock).status()
    if status.newest is None:
        raise RetypeRefused(
            f"no project backup in {config.backup_dir}: run dvr-backup first; nothing was changed"
        )
    if not status.fresh:
        raise RetypeRefused(
            f"the newest project backup is {describe_age(status.newest.age)} old, past the limit "
            f"of {describe_age(config.backup_max_age)}: run dvr-backup first; nothing was changed"
        )


def _plan(args: argparse.Namespace, sources: TrackSources, out: TextIO) -> int:
    request = _request(args)
    session = sources.connect(request.project, open_if_needed=False)
    plan = RetypeApplier(session, sources.channels_of, sources.clock).plan(request)
    if session.find_timeline(request.copy) is not None:
        taken = f"a timeline named {request.copy!r} exists: give the copy another name (--copy)"
        plan = RetypePlan(plan.asked, plan.tracks, plan.items, (*plan.refusals, taken))
    out.write(_plan_json(request, plan) if args.json else _plan_page(request, plan))
    return 0 if plan.ready else EXIT_FAILED


def _apply(args: argparse.Namespace, sources: TrackSources, out: TextIO, err: TextIO) -> int:
    request = _request(args)
    _fresh_backup(sources)
    session = sources.connect(request.project, open_if_needed=False)

    def notice() -> None:
        err.write(
            f"{PROG}: a dialog stays open in Resolve, so this script ends here. The copy "
            f"{request.copy!r} may be part done; {request.timeline!r} is as it was. Dismiss the "
            "dialog and remove the copy by hand.\n"
        )
        # The script ends without a clean exit, so the notice must leave the buffer first.
        err.flush()
        sources.on_stuck()

    applier = RetypeApplier(session, sources.channels_of, sources.clock)
    try:
        with dialog_watchdog(session.dialogs, sources.watch_s, notice):
            result = applier.apply(request)
    except RetypeFailed as error:
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    except KeyboardInterrupt:
        err.write(
            f"{PROG}: interrupted: the copy {request.copy!r} may be part done and not saved; "
            f"{request.timeline!r} is as it was\n"
        )
        return EXIT_INTERRUPTED
    out.write(result.to_json() if args.json else _apply_page(result))
    return 0 if result.succeeded else EXIT_FAILED


def execute(args: argparse.Namespace, sources: TrackSources, out: TextIO, err: TextIO) -> int:
    """Runs one command; `out` gets the page, `err` why it could not run or what went wrong."""
    LOG.info("%s %s --timeline %s", PROG, args.command, args.timeline)
    try:
        if args.command == "plan":
            return _plan(args, sources, out)
        return _apply(args, sources, out, err)
    # RetypeRefused is a ResolveError: nothing in Resolve was changed.
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    escape_unencodable(sys.stdout)
    escape_unencodable(sys.stderr)
    return execute(args, TrackSources.system(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
