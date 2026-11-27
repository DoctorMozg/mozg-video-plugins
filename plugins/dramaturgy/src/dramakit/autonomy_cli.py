"""The `autonomy` command: show or record the run contract of a package."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import TextIO

from dramakit.autonomy import (
    ASK_EVERYTHING,
    Autonomy,
    FindingMode,
    GateMode,
    TakeMode,
    read_autonomy,
    write_autonomy,
)
from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.errors import DramaError
from dramakit.freshness import Clock

LOG = logging.getLogger(__name__)
_SETTINGS = ("gates", "takes", "findings")


def autonomy_command(today: Clock) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Show the run contract beside a production package, or record it from the user's "
            "answers: which gates are merged (every, brief-and-final, final-only), which takes "
            "are put to the user (every, flagged) and how review findings are handled (ask, "
            "auto-fix). Recording needs all three and --words, the user's answer as given; "
            "a later record replaces the earlier one. Exit status 0, 2 when it could not run."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("--gates", choices=[mode.value for mode in GateMode])
        parser.add_argument("--takes", choices=[mode.value for mode in TakeMode])
        parser.add_argument("--findings", choices=[mode.value for mode in FindingMode])
        parser.add_argument("--words", help="the user's answer, as given")
        parser.set_defaults(handler=_handler(today))

    return Command("autonomy", "show or record which questions the user handed over", configure)


def _handler(today: Clock) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package = Path(args.package)
        if not package.is_file():
            raise DramaError(f"{package}: no such package file")
        given = [name for name in (*_SETTINGS, "words") if getattr(args, name) is not None]
        if not given:
            found = read_autonomy(package)
            out.write((ASK_EVERYTHING if found is None else found.text()) + "\n")
            return EXIT_OK
        missing = [name for name in (*_SETTINGS, "words") if name not in given]
        if missing:
            raise DramaError(f"a run contract is recorded whole; --{', --'.join(missing)} missing")
        try:
            autonomy = Autonomy(
                GateMode(args.gates),
                TakeMode(args.takes),
                FindingMode(args.findings),
                args.words,
                today().isoformat(),
            )
        except ValueError as error:
            raise DramaError(str(error)) from error
        path = write_autonomy(package, autonomy)
        out.write(f"run contract written to {path}: {autonomy.text()}\n")
        return EXIT_OK

    return handle
