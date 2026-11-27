"""The `footage` command: reads footage files, or lists how a package uses its clips."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import TextIO, TypeVar

from dramakit.cli import EXIT_FAILED, EXIT_OK, Command
from dramakit.errors import DramaError
from dramakit.footage_coverage import cover
from dramakit.footage_inventory import inventory_dict, read_inventory
from dramakit.footage_merge import write_into
from dramakit.footage_source import read_source
from dramakit.footage_transcript import read_transcript, transcript_dict
from dramakit.footage_view import inventory_text, transcript_text, written_text
from dramakit.package_loader import load_package
from dramakit.stages import Needs, require_parts

LOG = logging.getLogger(__name__)

_INVENTORY = "inventory file"
_TRANSCRIPT = "transcript file"
_Read = TypeVar("_Read")

# Where the clips meet the beats is in the shots, so coverage waits for the stage that writes them.
_COVERAGE_NEEDS: Needs = require_parts("brief", "footage", "script.beats", "shots")


def footage_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        inventory = actions.add_parser(
            "inventory",
            help="list the clips of a footage inventory",
            description="Read the output of `dvr-probe --json`, or a plain list of paths, and list "
            "the clips it gives a package: id, length, frame rate, sound and file. A file that "
            "could not be probed or holds no footage is listed apart with the reason. The file is "
            "not changed, and the exit status is 0 whenever it can be read. With --into the clips "
            "are also written into the footage list of a package: the clips it declares stay as "
            "they are, and a file it declares already is not added again. A file that was not "
            "probed has no length to write, so the command refuses (exit status 2) and the package "
            "is left alone.",
        )
        inventory.add_argument(
            "file", help="the inventory: `dvr-probe --json` output or a list of paths"
        )
        inventory.add_argument(
            "--into",
            metavar="PACKAGE",
            help="write the clips into the footage list of this production package, a JSON file",
        )
        inventory.add_argument("--json", action="store_true", help="print the clips as JSON")
        inventory.set_defaults(handler=_inventory)
        transcript = actions.add_parser(
            "transcript",
            help="list the segments of a transcript",
            description="Read a transcript as SRT, WebVTT or `dvr-transcribe` JSON and list its "
            "segments with their times. The file is not changed, and the exit status is 0 "
            "whenever it can be read.",
        )
        transcript.add_argument("file", help="the transcript: an SRT, WebVTT or JSON file")
        transcript.add_argument("--json", action="store_true", help="print the segments as JSON")
        transcript.set_defaults(handler=_transcript)
        coverage = actions.add_parser(
            "coverage",
            help="list how the shots of a package use its clips",
            description="Read a footage or mixed package whose shots are written and list each "
            "clip with the stretches cut from it. A gap is a beat or a shot that shows no footage, "
            "a footage shot that names no clip, an unknown clip or a bad range, a stretch that "
            "lies outside its clip, or a moment that two stretches of one clip show twice. The "
            "package is not changed. Exit status 0 when there is no gap, 1 when there is one, "
            "2 when the package cannot be read, is generated, or has no shots yet.",
        )
        coverage.add_argument("package", help="the production package, a JSON file")
        coverage.add_argument("--json", action="store_true", help="print the coverage as JSON")
        coverage.set_defaults(handler=_coverage)

    return Command("footage", "read footage files, or list how a package uses its clips", configure)


def _inventory(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.file)
    inventory = _read(path, _INVENTORY, read_inventory)
    LOG.info(
        "inventory %s: %d clips, %d not probed, %d not footage",
        path,
        len(inventory.clips),
        len(inventory.not_probed),
        len(inventory.not_footage),
    )
    written = None if args.into is None else write_into(Path(args.into), inventory)
    if args.json:
        report = inventory_dict(inventory, path.name)
        if written is not None:
            report["into"] = written.as_dict()
        out.write(json.dumps(report, indent=2) + "\n")
    else:
        out.write(inventory_text(inventory, path.name) + "\n")
        if written is not None:
            out.write("\n" + written_text(written) + "\n")
    return EXIT_OK


def _transcript(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.file)
    transcript = _read(path, _TRANSCRIPT, read_transcript)
    LOG.info(
        "transcript %s: %s, %d segments, %d words",
        path,
        transcript.format,
        len(transcript.segments),
        transcript.word_count,
    )
    if args.json:
        out.write(json.dumps(transcript_dict(transcript, path.name), indent=2) + "\n")
    else:
        out.write(transcript_text(transcript, path.name) + "\n")
    return EXIT_OK


def _coverage(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.package)
    report = cover(load_package(path, needs=_COVERAGE_NEEDS), str(path))
    LOG.info("coverage of %s: %d clips, %d gaps", path, len(report.clips), report.gaps)
    out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
    return EXIT_FAILED if report.gaps else EXIT_OK


def _read(path: Path, what: str, reader: Callable[[str], _Read]) -> _Read:
    text = read_source(path, what)
    try:
        return reader(text)
    except DramaError as error:
        raise DramaError(f"{what} {path}: {error}") from error
