"""The `producibility` command: the class of each generated shot and the rubric score it gives."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.package_loader import load_package
from dramakit.producibility import classify, report
from dramakit.sources import Sources
from dramakit.stages import Needs, require_parts

LOG = logging.getLogger(__name__)

# The class reads the shots and the bible rows they name, so the stage of the shots is enough.
NEEDS: Needs = require_parts("brief", "scenes", "shots")


def producibility_command(sources: Sources) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Class each generated shot of a package as low, medium or high risk for the video "
            "models, from the references, props and people it names, how its action moves, "
            "contact or handling, text in frame, the size of a prop next to a person and a face "
            "out of frame. Each shot that is not low lists its reasons, each with one restaging. "
            "The last line counts the shots by class and gives the score that criterion 11 of the "
            "review rubric reads. The limits are heuristics in data/producibility.json, UNTESTED "
            "as a predictor. The package is not changed."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.set_defaults(handler=_handler(sources))

    return Command(
        "producibility", "class each generated shot by how hard it is to make", configure
    )


def _handler(sources: Sources) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package = load_package(Path(args.package), needs=NEEDS)
        table = sources.catalog().producibility
        risks = classify(package, sources.catalog())
        LOG.info("producibility of %s: %d generated shots", args.package, len(risks))
        out.write(report(risks, table) + "\n")
        return EXIT_OK

    return handle
