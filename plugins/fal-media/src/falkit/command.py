"""What every falkit command shares: exit statuses, the command contract, log set-up, refusals."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Protocol, TextIO

from falkit.text import one_line

# One table for the whole tool, so a script can tell the outcomes apart.
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_SETUP = 4
EXIT_PENDING = 75

# The name every message of the tool starts with.
PROG = "falkit"


class Command(Protocol):
    """One subcommand of falkit: it names itself, takes its arguments and runs."""

    @property
    def name(self) -> str: ...

    @property
    def summary(self) -> str: ...

    def add_arguments(self, parser: argparse.ArgumentParser) -> None: ...

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        """Does the work; `out` gets the result, `err` the reason when there is none."""


def configure_logging(verbose: bool) -> None:
    # Expected failures are reported by the command itself, so only bugs and -v reach stderr.
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def refuse(prog: str, err: TextIO, error: Exception, status: int = EXIT_USAGE) -> int:
    """Says why the command could not run and returns the exit status for that."""
    err.write(f"{prog}: {one_line(str(error)) or type(error).__name__}\n")
    return status
