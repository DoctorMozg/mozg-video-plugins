"""The `rules` command: show a rule of the listing with its evidence."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TextIO

from pubkit.cli import EXIT_OK, Command
from pubkit.rules import RuleRegistry


def rules_command(registry: Callable[[], RuleRegistry]) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        listed = actions.add_parser("list", help="list every rule with its tier and check")
        listed.set_defaults(handler=lambda args, out, err: _list(registry(), out))
        shown = actions.add_parser(
            "show",
            help="show one rule with its evidence",
            description="Print a rule: tier, check, override, statement and each evidence entry. "
            "Exit status 0, or 2 for an id no rule has.",
        )
        shown.add_argument("rule_id", help="a rule id such as LST-005")
        shown.set_defaults(handler=lambda args, out, err: _show(registry(), args.rule_id, out))

    return Command("rules", "show the rules of the upload listing", configure)


def _list(registry: RuleRegistry, out: TextIO) -> int:
    for rule in registry:
        out.write(f"{rule.id}  {rule.tier.value}  {rule.check}  {rule.statement}\n")
    return EXIT_OK


def _show(registry: RuleRegistry, rule_id: str, out: TextIO) -> int:
    rule = registry.rule(rule_id)
    out.write(
        f"{rule.id}  {rule.tier.value}  override: {rule.override.value}  check: {rule.check}\n"
        f"{rule.statement}\n"
    )
    for entry in rule.evidence:
        checked = "UNTESTED" if entry.verified_on is None else f"verified {entry.verified_on}"
        out.write(f"- {entry.kind.value}: {entry.source} ({checked})\n")
        if entry.note:
            out.write(f"  {entry.note}\n")
    return EXIT_OK
