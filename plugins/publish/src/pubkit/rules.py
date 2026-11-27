"""The rules of the listing: each with its tier, its check, its owner and the evidence behind it."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Final

from pubkit.errors import DataFileError
from pubkit.findings import Finding, Issue, Severity, Status
from pubkit.strict_json import read_json_file
from pubkit.text import one_line
from pubkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

DEFAULT_PATH: Final = Path(__file__).resolve().parents[2] / "data" / "rules.json"
REVIEWER: Final = "reviewer"
_RULE_ID = re.compile("LST-[0-9]{3}")
_CHECK = re.compile(r"listing\.[a-z_]+")


class Tier(StrEnum):
    """Who may block on a rule: a script, a reviewer, the writer with a reason, or nobody."""

    STRUCTURAL = "structural_invariant"
    REVIEWED = "reviewed_invariant"
    CRAFT = "craft_default"
    TASTE = "taste_option"

    @property
    def ceiling(self) -> Severity:
        return {
            Tier.STRUCTURAL: Severity.ERROR,
            Tier.REVIEWED: Severity.ERROR,
            Tier.CRAFT: Severity.WARNING,
            Tier.TASTE: Severity.INFO,
        }[self]


class Override(StrEnum):
    WITH_REASON = "with_reason"
    NEVER = "never"


class EvidenceKind(StrEnum):
    MEASURED = "measured"
    COMMUNITY = "community"
    VENDOR = "vendor"
    THEORY = "theory"
    DEFINITION = "definition"


@dataclass(frozen=True)
class Evidence:
    """One source behind a rule: what was looked at, on whom, and when it was checked."""

    kind: EvidenceKind
    source: str
    population: str
    n: int | None
    verified_on: date | None
    note: str | None = None

    def __post_init__(self) -> None:
        require_text(self.source, "the source of an evidence entry")
        require_text(self.population, "the population of an evidence entry")
        if self.n is not None:
            require_whole(self.n, "the sample size of an evidence entry", least=1)
        if self.kind is EvidenceKind.MEASURED and self.n is None:
            raise ValueError("a measured evidence entry must give its sample size n")


@dataclass(frozen=True)
class Rule:
    id: str
    tier: Tier
    statement: str
    check: str
    skill: str
    override: Override
    evidence: tuple[Evidence, ...]

    def __post_init__(self) -> None:
        if not _RULE_ID.fullmatch(self.id):
            raise ValueError(f"a rule id is LST and three digits; got {self.id!r}")
        require_text(self.statement, f"the statement of {self.id}")
        if one_line(self.statement) != self.statement:
            raise ValueError(f"the statement of {self.id} must be a single clean line")
        require_text(self.skill, f"the owning skill of {self.id}")
        if self.check != REVIEWER and not _CHECK.fullmatch(self.check):
            raise ValueError(
                f"the check of {self.id} is listing.<name> or {REVIEWER!r}; got {self.check!r}"
            )
        if self.tier is Tier.STRUCTURAL and self.check == REVIEWER:
            raise ValueError(f"{self.id} is a structural invariant, so a script must check it")
        if self.tier in (Tier.CRAFT, Tier.TASTE) and self.override is not Override.WITH_REASON:
            raise ValueError(f"{self.id} is a {self.tier.value}, which a writer can override")
        if not self.evidence:
            raise ValueError(f"{self.id} needs at least one evidence entry")

    @property
    def runnable(self) -> bool:
        """Whether a script, not a judge, decides the rule."""
        return self.check != REVIEWER

    def finding_of(self, issue: Issue) -> Finding:
        """The finding an issue of this rule's check makes, at the tier's ceiling or the issue's
        own cap when that is milder."""
        ceiling = self.tier.ceiling
        if issue.at_most is not None and issue.at_most.rank < ceiling.rank:
            ceiling = issue.at_most
        return replace(
            Finding(
                rule=self.id,
                tier=self.tier.value,
                severity=ceiling,
                message=issue.message,
                quote=issue.quote,
                skill=self.skill,
                status=Status.VERIFIED if self.runnable else Status.UNVERIFIED,
            ),
            path=issue.path,
            fix_kind=issue.fix_kind,
            suggested_fix=issue.suggested_fix,
        )


@dataclass(frozen=True)
class RuleRegistry:
    rules: tuple[Rule, ...]

    def __post_init__(self) -> None:
        ids = [rule.id for rule in self.rules]
        if len(set(ids)) != len(ids):
            raise ValueError(f"a rule id is listed twice: {ids}")

    def __iter__(self) -> Iterator[Rule]:
        return iter(self.rules)

    def rule(self, rule_id: str) -> Rule:
        for each in self.rules:
            if each.id == rule_id:
                return each
        raise ValueError(f"no rule {rule_id}; the listing rules are {[r.id for r in self.rules]}")

    def judged(self) -> tuple[Rule, ...]:
        """The rules a judge reads, in the order of the file."""
        return tuple(rule for rule in self.rules if not rule.runnable)


def load_rules(path: Path = DEFAULT_PATH) -> RuleRegistry:
    """The shipped rules, or the file at `path`; a broken file raises DataFileError."""
    try:
        data = read_json_file(path, "the rules file")
        rows = data["rules"] if isinstance(data, Mapping) else None
        if not isinstance(rows, list):
            raise ValueError("the rules file holds no list of rules")
        registry = RuleRegistry(tuple(_rule(row) for row in rows))
    except (OSError, ValueError, KeyError) as error:
        raise DataFileError(f"{path}: {error}") from error
    LOG.info("loaded %d rules from %s", len(registry.rules), path)
    return registry


def _rule(row: object) -> Rule:
    if not isinstance(row, Mapping):
        raise ValueError(f"a rule is a JSON object, got {row!r}")
    return Rule(
        id=row["id"],
        tier=Tier(row["tier"]),
        statement=row["statement"],
        check=row["check"],
        skill=row["skill"],
        override=Override(row["override"]),
        evidence=tuple(_evidence(each) for each in row["evidence"]),
    )


def _evidence(row: Mapping[str, object]) -> Evidence:
    on = row.get("verified_on")
    return Evidence(
        kind=EvidenceKind(str(row["kind"])),
        source=row["source"],  # type: ignore[arg-type]
        population=row["population"],  # type: ignore[arg-type]
        n=row.get("n"),  # type: ignore[arg-type]
        verified_on=None if on is None else date.fromisoformat(str(on)),
        note=row.get("note"),  # type: ignore[arg-type]
    )
