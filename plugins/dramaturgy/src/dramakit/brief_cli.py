"""The `brief` command: what the brief of a package still leaves open, and the fields a song
analysis gives its song."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.brief_missing import brief_member, completeness
from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.package_loader import read_document, read_package
from dramakit.song_analysis import SongAnalysisError, read_song_analysis, song_digest
from dramakit.stages import Needs, require_parts

LOG = logging.getLogger(__name__)

# Only the brief is read: a package is asked about it as soon as the brief stage has written it.
NEEDS: Needs = require_parts("brief")


def brief_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        missing = actions.add_parser(
            "missing",
            help="list the brief questions that have no answer yet",
            description="List the fields of the brief that hold no value and have no assumptions "
            "entry starting with their name and a colon, for the family and mode of this brief: "
            "a footage brief is not asked for a style line or a generator profile, a wordless "
            "one not for a voice profile, and the script and the song a user brings are inputs "
            "and no questions. The package is not changed. Exit status 0 when every question "
            "has an answer or a recorded reason, 1 when some have not, 2 when the package "
            "cannot be read.",
        )
        missing.add_argument("package", help="the production package, a JSON file")
        missing.add_argument("--json", action="store_true", help="print the answer as JSON")
        missing.set_defaults(handler=_missing_handler())
        song = actions.add_parser(
            "song",
            help="print the brief.song fields that a song analysis measured",
            description="Print, as JSON, the brief.song fields that drama-brief writes from a "
            "song-analysis file (ffkit beats, or dvr-analyze-music --out): vocal_activity, "
            "where the voice sings, downbeats_s, where each bar starts, and hits_s, where the "
            "strongest accents fall, each only when the analysis measured it. The analysis is "
            "refused when its song.sha256 is not that of brief.song.file, or when a measure lies "
            "past brief.song.length_s. The package is not changed. Exit status 0 when the fields "
            "are printed, 2 when the package, its song file or the analysis cannot be read or do "
            "not fit.",
        )
        song.add_argument("package", help="the production package, a JSON file")
        song.add_argument("--analysis", required=True, help="the song-analysis file, a JSON file")
        song.set_defaults(handler=_song_handler())

    return Command(
        "brief", "check what the brief of a package leaves open, or read a song analysis", configure
    )


def _missing_handler() -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_file = Path(args.package)
        document = read_document(package_file)
        package = read_package(document, str(package_file), needs=NEEDS)
        held = brief_member(document, str(package_file))
        report = completeness(package.package_id, package.brief, held)
        LOG.info(
            "%s: %d of %d brief questions open", package_file, len(report.missing), report.asked
        )
        out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
        return EXIT_FAILED if report.missing else EXIT_OK

    return handle


def _song_handler() -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_file = Path(args.package)
        package = read_package(read_document(package_file), str(package_file), needs=NEEDS)
        song = package.brief.song
        if song is None:
            raise SongAnalysisError(f"the brief of {package_file} records no song to analyse")
        analysis = read_song_analysis(Path(args.analysis))
        fields = analysis.brief_fields(song, song_digest(package_file.parent, song))
        out.write(json.dumps(fields, indent=2) + "\n")
        return EXIT_OK

    return handle
