"""The `beats` command: the beats of two packages set against each other."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.beats_compare import compare_packages
from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.package import Package
from dramakit.package_loader import load_package
from dramakit.stages import Needs, require_parts

LOG = logging.getLogger(__name__)

# The beats and the runtime they tile are all a comparison reads of a package.
NEEDS: Needs = require_parts("brief", "script.beats")


def beats_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        comparing = actions.add_parser(
            "compare",
            help="list the beats added, removed and changed between two packages",
            description="Set the beats of NEW against those of OLD, matched by id: the beats NEW "
            "adds, the ones it removes, and the ones that differ, with the change of start, end "
            "and length in seconds and the other fields that changed. Neither package is "
            "changed. Exit status 0 when the beats are the same, 1 when they differ, 2 when a "
            "package cannot be read or has no beats or two beats with one id.",
        )
        comparing.add_argument("old", help="the production package before, a JSON file")
        comparing.add_argument("new", help="the production package after, a JSON file")
        comparing.add_argument("--json", action="store_true", help="print the comparison as JSON")
        comparing.set_defaults(handler=_compare_handler())

    return Command("beats", "compare the beats of two packages", configure)


def _compare_handler() -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        old, new = Path(args.old), Path(args.new)
        diff = compare_packages(_read(old), _read(new), (str(old), str(new)))
        LOG.info(
            "compared the beats of %s and %s: %d added, %d removed, %d changed",
            old,
            new,
            len(diff.added),
            len(diff.removed),
            len(diff.changed),
        )
        out.write((json.dumps(diff.as_dict(), indent=2) if args.json else diff.text()) + "\n")
        return EXIT_OK if diff.identical else EXIT_FAILED

    return handle


def _read(path: Path) -> Package:
    return load_package(path, needs=NEEDS)
