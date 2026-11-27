"""The `script` command: the fields of a package that come from its Fountain file."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.script_fill import fill_script
from dramakit.sources import Sources

LOG = logging.getLogger(__name__)


def script_command(sources: Sources) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        filling = actions.add_parser(
            "fill",
            help="write script.sha256 and script.words from the script file of a package",
            description="Write script.sha256 (the sha256 of the bytes of the script file) and "
            "script.words (the words PKG-003 counts) into the package, which names the file in "
            "script.file; nothing else in the package file changes, and a value that is already "
            "right is not written again. Then check that every beat anchor is found in the "
            "script, in the order of the beats. The fields are written whether or not the "
            "anchors fit. Exit status 0 when every anchor fits, 1 when some do not (each is "
            "listed with its path in the package), 2 when the command could not run.",
        )
        filling.add_argument("package", help="the production package, a JSON file")
        filling.add_argument("--json", action="store_true", help="print the result as JSON")
        filling.set_defaults(handler=_fill_handler(sources))

    return Command(
        "script", "fill the script fields of a package from its Fountain file", configure
    )


def _fill_handler(sources: Sources) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        filled = fill_script(Path(args.package), sources.catalog)
        out.write((json.dumps(filled.as_dict(), indent=2) if args.json else filled.text()) + "\n")
        return EXIT_FAILED if filled.anchor_issues else EXIT_OK

    return handle
