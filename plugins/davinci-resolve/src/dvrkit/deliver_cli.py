"""The dvr-deliver command line: encodes a master from Resolve and prints the QC report."""

from __future__ import annotations

import argparse
import logging
import shlex
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TextIO

from dvrkit.cli import EXIT_FAILED, refuse
from dvrkit.cli_io import escape_unencodable, write_new_text
from dvrkit.deliver import Report
from dvrkit.deliver_cli_args import PRESET, PROG, parse_args
from dvrkit.deliver_cli_report import (
    file_text,
    format_folder_report,
    format_platform_report,
    format_report,
)
from dvrkit.deliver_film import place_in_film
from dvrkit.deliver_folder import FolderDeliverer, FolderReport, FolderRequest
from dvrkit.deliver_platform_model import DEFAULT_MIN_FREE_GIB, PlatformReport, PlatformRequest
from dvrkit.deliver_platform_run import GateError, PlatformDeliverer
from dvrkit.deliver_run import Deliverer, ReviewDeliverer
from dvrkit.errors import ResolveError

LOG = logging.getLogger(__name__)


class Delivering(Protocol):
    """What the command needs from a deliverer, so that tests can stand one in."""

    def deliver(
        self, master: Path, out: Path, cover: Path, cover_at: float | None = None
    ) -> Report: ...


class FolderDelivering(Protocol):
    """What the command needs from a folder deliverer, so that tests can stand one in."""

    def deliver(self, request: FolderRequest) -> FolderReport: ...


class PlatformDelivering(Protocol):
    """What the command needs from a platform deliverer, so that tests can stand one in."""

    def deliver(self, request: PlatformRequest) -> PlatformReport: ...


def _default_cover(video: Path) -> Path:
    return video.with_name(f"{video.stem}_cover.png")


@dataclass(frozen=True)
class Targets:
    """Where a delivery goes; `report` is the QC report file, kept only for a film."""

    out: Path
    cover: Path
    report: Path | None = None


def _targets(args: argparse.Namespace, err: TextIO) -> Targets:
    """The files of the delivery: OUT and its cover, or new names in the delivery/ of the film."""
    if args.film is None:
        if args.out is None:
            raise ValueError("name the file to write (OUT), or the folder of the film (--film DIR)")
        return Targets(args.out, _default_cover(args.out) if args.cover is None else args.cover)
    placed = place_in_film(args.film, args.platform, as_json=args.json)
    err.write(f"{PROG}: no OUT given, so the video goes to {shlex.quote(str(placed.out))}\n")
    return Targets(placed.out, placed.cover if args.cover is None else args.cover, placed.report)


def _keep_report(path: Path | None, text: str, err: TextIO) -> None:
    """Keeps the QC report beside the delivery; the delivery is made, so a failure only warns."""
    if path is None:
        return
    try:
        write_new_text(path, text)
    except OSError as error:
        LOG.warning("the QC report could not be written to %s: %s", path, error)
        err.write(f"{PROG}: the QC report could not be written to {path} ({error})\n")
        return
    err.write(f"{PROG}: QC report written to {shlex.quote(str(path))}\n")


def execute(args: argparse.Namespace, deliverer: Delivering, out: TextIO, err: TextIO) -> int:
    """Delivers one master, writing the report to `out` or the reason it could not to `err`."""
    try:
        targets = _targets(args, err)
        report = deliverer.deliver(args.master, targets.out, targets.cover, args.cover_at)
    # A ValueError covers a bad cover time or a name with no stem; an OSError a file that fails.
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    text = format_report(report) + "\n"
    out.write(text)
    _keep_report(targets.report, text, err)
    return EXIT_FAILED if report.problems else 0


def _request_of(args: argparse.Namespace, targets: Targets) -> PlatformRequest:
    return PlatformRequest(
        master=args.master,
        out=targets.out,
        cover=targets.cover,
        platform=args.platform,
        cover_at=args.cover_at,
        min_free_gib=DEFAULT_MIN_FREE_GIB if args.min_free_gib is None else args.min_free_gib,
    )


def execute_platform(
    args: argparse.Namespace, deliverer: PlatformDelivering, out: TextIO, err: TextIO
) -> int:
    """Delivers one master for a platform: status 0 clean, 1 a failure was found, 2 nothing made."""
    try:
        targets = _targets(args, err)
        report = deliverer.deliver(_request_of(args, targets))
    except GateError as error:
        # The file exists, so this is no refusal: the gate just could not say anything about it.
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    text = report.as_json() if args.json else format_platform_report(report) + "\n"
    out.write(text)
    _keep_report(targets.report, text, err)
    return 0 if report.ok else EXIT_FAILED


def _keep_file_reports(report: FolderReport, err: TextIO) -> None:
    for each in report.files:
        path = report.folder / f"{each.platform}_qc.txt"
        _keep_report(path, file_text(each) + "\n", err)


def execute_folder(
    args: argparse.Namespace, deliverer: FolderDelivering, out: TextIO, err: TextIO
) -> int:
    """Delivers a folder for every platform: status 0 clean, 1 a file failed a check, 2 refused."""
    try:
        request = FolderRequest(
            master=args.master,
            film=args.film,
            horizontal=args.horizontal,
            cover_at=args.cover_at,
            min_free_gib=DEFAULT_MIN_FREE_GIB if args.min_free_gib is None else args.min_free_gib,
            covers=args.covers,
            boxes=args.boxes,
        )
        report = deliverer.deliver(request)
    except GateError as error:
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.write(format_folder_report(report) + "\n")
    _keep_file_reports(report, err)
    return 0 if report.ok else EXIT_FAILED


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    # The finish passes and the encode take minutes, so progress is shown without asking.
    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=level, format="%(message)s", stream=sys.stderr)
    if args.profile == "platforms":
        escape_unencodable(sys.stdout)
        return execute_folder(
            args, FolderDeliverer(PlatformDeliverer(), ReviewDeliverer()), sys.stdout, sys.stderr
        )
    if args.platform is None:
        deliverer = ReviewDeliverer() if args.profile == "review" else Deliverer(PRESET)
        return execute(args, deliverer, sys.stdout, sys.stderr)
    escape_unencodable(sys.stdout)
    return execute_platform(args, PlatformDeliverer(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
