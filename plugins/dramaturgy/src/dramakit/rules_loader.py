"""Reads data/rules.json into a RuleRegistry and reports every faulty rule, not just the first."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.findings import Severity
from dramakit.jsondata import (
    as_choice,
    as_choices,
    as_list,
    as_object,
    as_text,
    as_texts,
    broken,
    describe,
    guarded,
    read_binds,
    read_each,
    read_evidence_list,
)
from dramakit.rules import Mode, Override, RaisedOn, Rule, RuleRegistry, Tier
from dramakit.stages import writer_of
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "rules.json"

_RULE_KEYS = ("id", "tier", "statement", "check", "skill", "override", "evidence")
_RULE_OPTIONAL_KEYS = (
    "evaluator",
    "applies_to",
    "modes",
    "binds",
    "rests_on",
    "idle_when_empty",
    "raised_on",
)

# Commands take the loader as an argument, so a test can serve a small registry.
RegistrySource = Callable[[], RuleRegistry]


def load_registry(path: Path | None = None) -> RuleRegistry:
    """Loads the shipped registry, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the rules registry")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    registry = parse_registry(data, str(target))
    LOG.info("loaded %d rules from %s", len(registry.rules), target)
    return registry


def parse_registry(data: object, source: str) -> RuleRegistry:
    """Builds the registry from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", ("families", "skills", "rules"))
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    families: tuple[str, ...] = guarded(problems, lambda: as_texts(top["families"], "families"), ())
    skills: tuple[str, ...] = guarded(problems, lambda: as_texts(top["skills"], "skills"), ())
    raw_rules: list[object] = guarded(problems, lambda: as_list(top["rules"], "rules"), [])
    rules = read_each(problems, "rules", raw_rules, _rule)
    if problems:
        raise broken(source, problems)
    try:
        return RuleRegistry(families, skills, tuple(rules))
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _rule(value: object) -> Rule:
    obj = as_object(value, "the rule", _RULE_KEYS, _RULE_OPTIONAL_KEYS)
    return Rule(
        id=as_text(obj["id"], "id"),
        tier=as_choice(obj["tier"], "tier", Tier),
        statement=as_text(obj["statement"], "statement"),
        check=as_text(obj["check"], "check"),
        skill=as_text(obj["skill"], "skill"),
        override=as_choice(obj["override"], "override", Override),
        evidence=read_evidence_list(obj["evidence"], "evidence"),
        applies_to=as_texts(obj.get("applies_to", []), "applies_to"),
        modes=as_choices(obj.get("modes", []), "modes", Mode),
        binds=read_binds(obj.get("binds")),
        rests_on=as_texts(obj.get("rests_on", []), "rests_on"),
        evaluator=as_text(obj["evaluator"], "evaluator") if "evaluator" in obj else None,
        idle_when_empty=_parts(obj.get("idle_when_empty", [])),
        raised_on=_raised(obj.get("raised_on", {})),
    )


def _parts(value: object) -> tuple[str, ...]:
    """Parts of the package file by path; the stages module names them, so a typo is refused."""
    parts = as_texts(value, "idle_when_empty")
    for part in parts:
        writer_of(part)
    return parts


def _raised(value: object) -> tuple[RaisedOn, ...]:
    """Severities above the tier's ceiling, keyed by generator profile name."""
    if not isinstance(value, dict):
        raise ValueError(
            f"raised_on must be an object of generator profile names and severities, "
            f"got {describe(value)}"
        )
    return tuple(
        RaisedOn(profile, as_choice(severity, f"raised_on.{profile}", Severity))
        for profile, severity in value.items()
    )
