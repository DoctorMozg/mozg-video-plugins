"""Puts the commands together into the `pubkit` program that `python3 -m pubkit` runs."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import TextIO

from pubkit.cli import CommandLine
from pubkit.listing_cli import listing_command
from pubkit.rules import load_rules
from pubkit.rules_cli import rules_command


def main(
    argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    """Runs pubkit with the shipped rules; the arguments default to the process's."""
    line = CommandLine("pubkit", (listing_command(load_rules), rules_command(load_rules)))
    return line.run(sys.argv[1:] if argv is None else argv, out or sys.stdout, err or sys.stderr)
