"""The `rates` command: lists the numbers of a language pack and shows the evidence for one."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from datetime import date
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.data_text import number_text
from dramakit.freshness import Clock
from dramakit.rates import GROUPS, Rate
from dramakit.rates_loader import RatePackSource
from dramakit.text import counted
from dramakit.view import INDENT, binds_text, evidence_json, evidence_lines

LOG = logging.getLogger(__name__)


def rates_command(load: RatePackSource, today: Clock) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        listing = actions.add_parser(
            "list",
            help="list rates without their evidence",
            description="List the rates of the language pack, in id order.",
        )
        listing.add_argument("--group", choices=list(GROUPS), help="keep the rates of one group")
        listing.add_argument("--json", action="store_true", help="print the rates as JSON")
        listing.set_defaults(handler=_list_handler(load))
        showing = actions.add_parser(
            "show",
            help="show one rate with its evidence",
            description="Show one rate with every source behind it and how old each check is.",
        )
        showing.add_argument("rate_id", help="such as tempo.eleven_v3")
        showing.add_argument("--json", action="store_true", help="print the rate as JSON")
        showing.set_defaults(handler=_show_handler(load, today))

    return Command(
        "rates", "list the speech and runtime rates or show the evidence for one", configure
    )


def _list_handler(load: RatePackSource) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        pack = load()
        rates = pack.select(args.group)
        LOG.info(
            "%d of %d %s rates match group %s",
            len(rates),
            len(pack.rates),
            pack.language,
            args.group,
        )
        if args.json:
            data = {"language": pack.language, "rates": [_brief(rate) for rate in rates]}
            out.write(json.dumps(data, indent=2) + "\n")
        else:
            out.write(_listing(rates))
        return EXIT_OK

    return handle


def _show_handler(load: RatePackSource, today: Clock) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        rate = load().get(args.rate_id)
        day = today()
        if args.json:
            out.write(json.dumps(_detailed(rate, day), indent=2) + "\n")
        else:
            out.write(_detail(rate, day))
        return EXIT_OK

    return handle


def _brief(rate: Rate) -> dict[str, object]:
    # The evidence is most of the file; a skill reads it with `show` when it needs one rate's.
    data = rate.as_dict()
    del data["evidence"]
    return data


def _detailed(rate: Rate, today: date) -> dict[str, object]:
    data = rate.as_dict()
    data["evidence"] = evidence_json(rate.evidence, today)
    return data


def _band(rate: Rate) -> str:
    low, high = rate.band
    return f"{number_text(low)} to {number_text(high)}"


def _figures(rate: Rate) -> str:
    if rate.low is None:
        return number_text(rate.number)
    return _band(rate) if rate.value is None else f"{number_text(rate.value)} ({_band(rate)})"


def _listing(rates: Sequence[Rate]) -> str:
    lines: list[str] = []
    for rate in rates:
        lines.append(f"{rate.id}  {rate.unit.value}  {_figures(rate)}")
        lines.append(f"{INDENT}{rate.what}")
        if binds := binds_text(rate.binds):
            lines.append(f"{INDENT}(binds {binds})")
    lines.append(counted(len(rates), "rate"))
    return "\n".join(lines) + "\n"


def _detail(rate: Rate, today: date) -> str:
    lines = [
        f"{rate.id}  {rate.unit.value}",
        f"{INDENT}{rate.what}",
        f"value: {'none' if rate.value is None else number_text(rate.value)}",
        f"band: {'none' if rate.low is None else _band(rate)}",
        f"binds: {binds_text(rate.binds) or 'nothing, so the rate holds for any model and voice'}",
        f"evidence: {len(rate.evidence)}",
        *evidence_lines(rate.evidence, today),
    ]
    return "\n".join(lines) + "\n"
