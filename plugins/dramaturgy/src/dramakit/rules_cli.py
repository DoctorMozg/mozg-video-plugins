"""The `rules` command: lists the rules one skill has to follow and shows the evidence for one."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from datetime import date
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.freshness import Clock
from dramakit.rules import AREAS, REVIEWER, Mode, Rule, RuleQuery, RuleRegistry, Tier
from dramakit.rules_loader import RegistrySource
from dramakit.text import counted
from dramakit.view import INDENT, binds_text, evidence_json, evidence_lines

LOG = logging.getLogger(__name__)


def rules_command(load: RegistrySource, today: Clock) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        listing = actions.add_parser(
            "list",
            help="list rules without their evidence",
            description="List the rules that match every filter given, in id order.",
        )
        listing.add_argument("--tier", choices=[tier.value for tier in Tier])
        listing.add_argument("--skill", help="the skill that owns the rule, such as drama-shots")
        listing.add_argument("--area", choices=list(AREAS.values()))
        listing.add_argument("--family", help="keep the rules that apply to this content family")
        listing.add_argument("--mode", choices=[mode.value for mode in Mode])
        listing.add_argument(
            "--check",
            help="the check that decides the rule, such as package.hash_chain; "
            f"{REVIEWER} keeps the rules a person judges",
        )
        listing.add_argument("--json", action="store_true", help="print the rules as JSON")
        listing.set_defaults(handler=_list_handler(load))
        showing = actions.add_parser(
            "show",
            help="show one rule with its evidence",
            description="Show one rule with every source behind it and how old each check is.",
        )
        showing.add_argument("rule_id", help="such as SHT-001")
        showing.add_argument("--json", action="store_true", help="print the rule as JSON")
        showing.set_defaults(handler=_show_handler(load, today))

    return Command(
        "rules", "list the rules of the registry or show the evidence for one", configure
    )


def _list_handler(load: RegistrySource) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        registry = load()
        query = RuleQuery(
            tier=None if args.tier is None else Tier(args.tier),
            skill=args.skill,
            area=args.area,
            family=args.family,
            mode=None if args.mode is None else Mode(args.mode),
        )
        rules = registry.select(query)
        if args.check is not None:
            rules = _decided_by(registry, rules, args.check)
        LOG.info(
            "%d of %d rules match %s, check %s", len(rules), len(registry.rules), query, args.check
        )
        if args.json:
            out.write(json.dumps({"rules": [_brief(rule) for rule in rules]}, indent=2) + "\n")
        else:
            out.write(_listing(rules))
        return EXIT_OK

    return handle


def _show_handler(load: RegistrySource, today: Clock) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        rule = load().get(args.rule_id)
        day = today()
        if args.json:
            out.write(json.dumps(_detailed(rule, day), indent=2) + "\n")
        else:
            out.write(_detail(rule, day))
        return EXIT_OK

    return handle


def _decided_by(registry: RuleRegistry, rules: Sequence[Rule], check: str) -> tuple[Rule, ...]:
    # RuleQuery has no check filter, so the name is validated here the way it validates the others.
    known = sorted({rule.check for rule in registry.rules})
    if check not in known:
        raise ValueError(f"unknown check {check!r}; choose from {known}")
    return tuple(rule for rule in rules if rule.check == check)


def _brief(rule: Rule) -> dict[str, object]:
    # The evidence is most of the file; a skill reads it with `show` when it needs one rule's.
    data = rule.as_dict()
    del data["evidence"]
    return data


def _detailed(rule: Rule, today: date) -> dict[str, object]:
    data = rule.as_dict()
    data["evidence"] = evidence_json(rule.evidence, today)
    return data


def _scope(rule: Rule) -> str:
    parts: list[str] = []
    if rule.applies_to:
        parts.append("families " + ", ".join(rule.applies_to))
    if rule.modes:
        parts.append("modes " + ", ".join(mode.value for mode in rule.modes))
    if binds := binds_text(rule.binds):
        parts.append("binds " + binds)
    return "; ".join(parts)


def _listing(rules: Sequence[Rule]) -> str:
    lines: list[str] = []
    for rule in rules:
        lines.append(f"{rule.id}  {rule.tier.value}  {rule.check}  {rule.skill}")
        lines.append(f"{INDENT}{rule.statement}")
        if scope := _scope(rule):
            lines.append(f"{INDENT}({scope})")
    lines.append(counted(len(rules), "rule"))
    return "\n".join(lines) + "\n"


def _ceiling(rule: Rule) -> str:
    raised = "".join(f", {each.severity.value} on {each.profile}" for each in rule.raised_on)
    return f"a finding is {rule.tier.ceiling.value} at most{raised}"


def _detail(rule: Rule, today: date) -> str:
    lines = [
        f"{rule.id}  {rule.tier.value}  ({_ceiling(rule)}; override: {rule.override.value})",
        f"{INDENT}{rule.statement}",
        f"check: {rule.check}",
        *([f"evaluator: {rule.evaluator}"] if rule.evaluator else []),
        *([f"idle when empty: {', '.join(rule.idle_when_empty)}"] if rule.idle_when_empty else []),
        f"skill: {rule.skill}",
        f"families: {', '.join(rule.applies_to) or 'all'}",
        f"modes: {', '.join(mode.value for mode in rule.modes) or 'all'}",
        f"binds: {binds_text(rule.binds) or 'nothing, so the rule holds for any model and voice'}",
        *([f"rests on: {', '.join(rule.rests_on)}"] if rule.rests_on else []),
        f"evidence: {len(rule.evidence)}",
        *evidence_lines(rule.evidence, today),
    ]
    return "\n".join(lines) + "\n"
