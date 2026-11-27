"""The `plates` command: measures on the picture files of plates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.view_similarity import UNMOVED_AT, GreyReader, Verdict, compare, ffmpeg_grey


def plates_command(read: GreyReader = ffmpeg_grey) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        comparing = actions.add_parser(
            "compare",
            help="say whether a view of a place moved the camera of its base plate",
            description="Correlate a drawn view of a place with the base plate it was made from, "
            "as it is and mirrored, on a small grid of grey pixels (ffmpeg, no model). A view "
            "that correlates with the plate at or above --threshold is the plate's camera again "
            "(unmoved) or its mirror image (mirrored); that is the way an edit of a plate "
            "failed in a live check. The threshold is UNTESTED against a view that did move. "
            "Exit status 0 when the view moved, 1 when it did not, 2 when the command could not "
            "run.",
        )
        comparing.add_argument("base", help="the picture of the base plate")
        comparing.add_argument("view", help="the picture of the view")
        comparing.add_argument(
            "--threshold", type=float, default=UNMOVED_AT, help=f"default {UNMOVED_AT:g}"
        )
        comparing.add_argument("--json", action="store_true", help="print the result as JSON")
        comparing.set_defaults(handler=_compare_handler(read))

    return Command("plates", "measure the picture files of plates", configure)


def _compare_handler(read: GreyReader) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        result = compare(Path(args.base), Path(args.view), read, args.threshold)
        out.write((json.dumps(result.as_dict(), indent=2) if args.json else result.text()) + "\n")
        return EXIT_OK if result.verdict is Verdict.MOVED else EXIT_FAILED

    return handle
