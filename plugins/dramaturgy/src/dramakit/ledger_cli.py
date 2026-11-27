"""The `ledger` command: the continuity of a production package, shot by shot."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command
from dramakit.errors import DramaError
from dramakit.ledger_table import build_ledger
from dramakit.ledger_view import ledger_text
from dramakit.package_loader import load_package
from dramakit.stages import Needs, require_parts
from dramakit.subject import Unavailable

LOG = logging.getLogger(__name__)

# The ledger follows the shots through their scenes; the sound and the provenance come later.
NEEDS: Needs = require_parts("brief", "scenes", "shots")


def ledger_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Print the continuity ledger of a production package: for each shot in play order its "
            "scene, camera side, who stands where and which way each faces, the tracked levels and "
            "the start and end state, with every flip marked. The package is not changed, and the "
            "exit status is 0 even for a flip: `check` judges it."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("--json", action="store_true", help="print the ledger as JSON")
        parser.set_defaults(handler=_handle)

    return Command("ledger", "print the continuity of a package, shot by shot", configure)


def _handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    package_file = Path(args.package)
    package = load_package(package_file, needs=NEEDS)
    try:
        ledger = build_ledger(package)
    except Unavailable as error:
        raise DramaError(f"{package_file}: cannot build the ledger: {error}") from error
    LOG.info("ledger of %s: %d rows", package_file, len(ledger.rows))
    if args.json:
        out.write(json.dumps(ledger.as_dict(package_file.name), indent=2) + "\n")
    else:
        out.write(ledger_text(ledger) + "\n")
    return EXIT_OK
