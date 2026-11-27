"""The `takes` command: what the kept takes of a ledger export show against the package, and where
the windows of each take fit. The package is not changed: every line is a proposal."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command
from dramakit.package import Package
from dramakit.package_loader import load_package
from dramakit.stages import Needs, require_parts
from dramakit.take_record import TakeRecord, read_take_record
from dramakit.takes_fit import FitKind, OnsetLock, TakesFit, WindowFit, fit_takes
from dramakit.takes_observe import ObservedTake, TakesObserved, Unobserved, observe_takes
from dramakit.takes_sync import TOLERANCE_S, EventKind, EventSync
from dramakit.text import counted, one_line

LOG = logging.getLogger(__name__)

NEEDS: Needs = require_parts("brief", "scenes", "shots")
_UNCHANGED = "Nothing in the package changes until the person accepts a proposal."


def takes_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        observing = actions.add_parser(
            "observe",
            help="list where the kept takes differ from the plan",
            description="Hold what each kept take of the ledger export shows at the out point of "
            "a window against the plan of that shot: who stands where and faces which way, what "
            "each hand holds, what each subject wears, the tracked states, the props, the end "
            "state, the time of day and the light. Each take that differs gets one proposal: "
            "start_state (the next shot starts from the frame), carried_sentence (a sentence "
            "carries what a hand holds into the next shot) or retake. Free text counts as shown "
            "when it names half of the planned words. --json writes the rows that "
            "`dramakit review page --observed` puts on the review page. Exit status 0 whatever "
            "differs, 2 when the files cannot be read.",
        )
        _inputs(observing)
        observing.set_defaults(handler=_observe)
        fitting = actions.add_parser(
            "fit",
            help="fit windows inside the usable stretches of the kept takes",
            description="Place each window of a kept take inside the stretches of it that may be "
            "cut, keeping its planned length and staying within the length asked of the take. A "
            "window that plays against the song, the sound under it or a lip-synced line, or that "
            "an insert hangs on, never moves; an insert is proposed at the nearest impact onset "
            "in the window of its anchor. The event_s of a sync_sfx shot is held against the "
            f"nearest impact onset in its window, and one more than {TOLERANCE_S:g} s away "
            "(UNTESTED; the one kept pair read on 2026-11-19 never exercised it) is "
            "proposed as the new event_s; a take the scan never looked at reads not measured. "
            "Exit status 0 whatever fits, 2 when the files cannot be read.",
        )
        _inputs(fitting)
        fitting.set_defaults(handler=_fit)

    return Command("takes", "hold kept takes against the plan, or fit windows to them", configure)


def _inputs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("package", help="the production package, a JSON file")
    parser.add_argument(
        "--ledger",
        required=True,
        metavar="EXPORT",
        help="the file `falkit ledger export` writes, at generation-ledger 0.14.0",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def _read(args: argparse.Namespace) -> tuple[Package, TakeRecord]:
    LOG.info("takes %s: %s against %s", args.action, args.package, args.ledger)
    return load_package(Path(args.package), needs=NEEDS), read_take_record(Path(args.ledger))


def _observe(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    package, record = _read(args)
    found = observe_takes(package, record)
    if args.json:
        out.write(json.dumps(_observed_json(found, package, record), indent=2) + "\n")
    else:
        out.write(_observed_text(found))
    return EXIT_OK


def _fit(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    package, record = _read(args)
    found = fit_takes(package, record)
    if args.json:
        out.write(json.dumps(_fit_json(found, package, record), indent=2) + "\n")
    else:
        out.write(_fit_text(found))
    return EXIT_OK


def _observed_json(found: TakesObserved, package: Package, record: TakeRecord) -> dict[str, object]:
    """The rows in the shape of the review page's `observed` list, every proposal still open."""
    return {
        "package_id": package.package_id,
        "ledger_id": record.ledger_id,
        "observed": [_row_json(each) for each in found.takes],
        "unobserved": [{"shot": each.shot_id, "reason": each.reason} for each in found.unobserved],
    }


def _row_json(row: ObservedTake) -> dict[str, object]:
    proposal = row.proposal
    return {
        "shot": row.shot_id,
        "at_s": row.at_s,
        "differences": [
            {"about": each.about, "planned": each.planned, "observed": each.observed}
            for each in row.differences
        ],
        "proposal": {
            "kind": proposal.kind.value,
            "text": proposal.text,
            "target": proposal.target,
            "status": "open",
        },
    }


def _observed_text(found: TakesObserved) -> str:
    lines: list[str] = []
    for row in found.takes:
        lines.append(f"{row.shot_id}: the take of {row.owner_id} at {row.at_s:g} s")
        lines += [
            f"  {one_line(each.about)}: planned {one_line(each.planned)}; "
            f"observed {one_line(each.observed)}"
            for each in row.differences
        ]
        proposal = row.proposal
        lines.append(
            f"  propose {proposal.kind.value} for {proposal.target}: {one_line(proposal.text)}"
        )
    lines += [_unobserved_line(each) for each in found.unobserved]
    differ = counted(len(found.takes), "take differs", "takes differ")
    unseen = counted(len(found.unobserved), "window")
    lines.append(f"{differ} from the plan; {unseen} not observed. {_UNCHANGED}")
    return "\n".join(lines) + "\n"


def _unobserved_line(each: Unobserved) -> str:
    return f"not observed: {each.shot_id}: {one_line(each.reason)}"


def _fit_json(found: TakesFit, package: Package, record: TakeRecord) -> dict[str, object]:
    return {
        "package_id": package.package_id,
        "ledger_id": record.ledger_id,
        "windows": [_window_json(each) for each in found.windows],
        "locks": [_lock_json(each) for each in found.locks],
        "events": [_event_json(each) for each in found.events],
    }


def _window_json(window: WindowFit) -> dict[str, object]:
    found: dict[str, object] = {
        "shot": window.shot_id,
        "take_of": window.owner_id,
        "kind": window.kind.value,
        "in_s": window.in_s,
        "out_s": window.out_s,
        "reason": window.reason,
    }
    if window.moved_to is not None:
        found["moved_to"] = {"in_s": window.moved_to[0], "out_s": window.moved_to[1]}
    return found


def _lock_json(lock: OnsetLock) -> dict[str, object]:
    return {
        "insert": lock.insert_id,
        "anchor": lock.anchor_id,
        "at_s": lock.at_s,
        "onset_s": lock.onset_s,
        "locked_at_s": lock.locked_at_s,
    }


def _event_json(event: EventSync) -> dict[str, object]:
    found: dict[str, object] = {
        "shot": event.shot_id,
        "take_of": event.owner_id,
        "event_s": event.event_s,
        "kind": event.kind.value,
        "reason": event.reason,
    }
    if event.onset_s is not None:
        found["onset_s"] = event.onset_s
    return found


def _event_line(event: EventSync) -> str:
    if event.kind is EventKind.MOVE:
        return f"{event.shot_id}: event_s {event.event_s:g} to {event.onset_s:g}: {event.reason}"
    return f"{event.shot_id}: event_s {event.event_s:g}, {event.kind.value}: {event.reason}"


def _fit_text(found: TakesFit) -> str:
    lines = [
        f"{each.shot_id}: {each.kind.value}, {each.in_s:g} to {each.out_s:g} s of the take of "
        f"{each.owner_id}: {one_line(each.reason)}"
        for each in found.windows
    ]
    lines += [
        f"{each.insert_id}: at_s {each.at_s:g} to {each.locked_at_s:g}, the impact onset at "
        f"{each.onset_s:g} s of the take under {each.anchor_id}"
        for each in found.locks
    ]
    lines += [_event_line(each) for each in found.events]
    moves = sum(each.kind is FitKind.MOVE for each in found.windows)
    shifts = sum(each.kind is EventKind.MOVE for each in found.events)
    lines.append(
        f"{counted(moves, 'window')} to move, {counted(len(found.locks), 'insert')} to lock, "
        f"{counted(shifts, 'event')} to move. {_UNCHANGED}"
    )
    return "\n".join(lines) + "\n"
