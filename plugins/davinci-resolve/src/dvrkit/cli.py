"""What the dvr-* command lines have in common: exit statuses, log set-up and refusals."""

from __future__ import annotations

import logging
import sys
from typing import TextIO

EXIT_FAILED = 1
EXIT_USAGE = 2


def configure_logging(verbose: bool) -> None:
    # Expected failures are reported by the tool itself, so only bugs and -v reach stderr.
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def refuse(prog: str, err: TextIO, error: Exception) -> int:
    """Says why the command could not run and returns the exit status for that."""
    err.write(f"{prog}: {error}\n")
    return EXIT_USAGE
