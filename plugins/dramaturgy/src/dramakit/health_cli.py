"""The `health` command: whether the data the plugin ships can be trusted today."""

from __future__ import annotations

import argparse
from collections.abc import Set as AbstractSet
from typing import TextIO

from dramakit.cli import Command
from dramakit.freshness import Clock
from dramakit.health import run
from dramakit.sources import Sources


def health_command(sources: Sources, today: Clock, implemented: AbstractSet[str]) -> Command:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        report = run(sources, today(), implemented)
        out.write((report.as_json() if args.json else report.render()) + "\n")
        return report.exit_code(args.strict)

    def configure(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--strict", action="store_true", help="exit 1 on a warning too")
        parser.add_argument("--json", action="store_true", help="print the report as JSON")
        parser.set_defaults(handler=handle)

    return Command(
        "health", "check the shipped data: that it loads and how old its facts are", configure
    )
