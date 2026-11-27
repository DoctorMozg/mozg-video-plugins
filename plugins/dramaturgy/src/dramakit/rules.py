"""The rules registry: each rule with its tier, check, owner and the evidence behind it."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TypeVar

from dramakit.check_names import CHECK_NAME
from dramakit.evidence import Binds, Evidence
from dramakit.findings import Finding, Issue, Severity, Status, Waiver
from dramakit.text import one_line
from dramakit.validate import require_text

# The area of the rules that hold an episode to the canon of its series.
CANON_AREA = "canon"
AREAS = {
    "SCR": "script",
    "CHR": "character",
    "DLG": "dialogue",
    "SHT": "shot",
    "TIM": "timing",
    "SND": "sound",
    "PKG": "package",
    "CAN": CANON_AREA,
}
REVIEWER = "reviewer"
NO_CHECK = "none"
# The data a rule can rest on: rows of the rate pack, the family table, the profiles and the names.
REFERENCE_KINDS = ("rate", "family", "profile", "names")

_RULE_ID = re.compile("(" + "|".join(AREAS) + ")-[0-9]{3}")
_REFERENCE = re.compile("(" + "|".join(REFERENCE_KINDS) + r"):[a-z0-9][a-z0-9_.-]*(/[a-z0-9_]+)?")
_WORD = re.compile(r"[a-z][a-z0-9-]*")
_PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9.-]*")

T = TypeVar("T")


class Tier(StrEnum):
    """Who may block on a rule: a script, a reviewer, the writer with a reason, or nobody."""

    STRUCTURAL = "structural_invariant"
    REVIEWED = "reviewed_invariant"
    CRAFT = "craft_default"
    TASTE = "taste_option"

    @property
    def ceiling(self) -> Severity:
        return _CEILINGS[self]


_CEILINGS = {
    Tier.STRUCTURAL: Severity.ERROR,
    Tier.REVIEWED: Severity.ERROR,
    Tier.CRAFT: Severity.WARNING,
    Tier.TASTE: Severity.INFO,
}


class Override(StrEnum):
    WITH_REASON = "with_reason"
    NEVER = "never"


class Mode(StrEnum):
    """The brief modes of the production package."""

    GENERATED = "generated"
    FOOTAGE = "footage"
    MIXED = "mixed"


@dataclass(frozen=True)
class RaisedOn:
    """A generator profile on which a rule's findings go above the ceiling of its tier."""

    profile: str
    severity: Severity

    def __post_init__(self) -> None:
        if not isinstance(self.profile, str) or not _PROFILE_NAME.fullmatch(self.profile):
            raise ValueError(
                "a raised severity names a generator profile without its revision, "
                f"such as h3-max; got {self.profile!r}"
            )
        if not isinstance(self.severity, Severity):
            raise ValueError(
                f"the severity on {self.profile} must be a Severity, got {self.severity!r}"
            )


@dataclass(frozen=True)
class Rule:
    """A rule of the plugin. Empty `applies_to` and `modes` mean every family and every mode.
    `rests_on` names the data rows its numbers come from; `evaluator` the pass that judges it.
    """

    id: str
    tier: Tier
    statement: str
    check: str
    skill: str
    override: Override
    evidence: tuple[Evidence, ...]
    applies_to: tuple[str, ...] = ()
    modes: tuple[Mode, ...] = ()
    binds: Binds = field(default_factory=Binds)
    rests_on: tuple[str, ...] = ()
    evaluator: str | None = None
    # Parts of the package a judged rule reads; when each is written and empty, no judge runs it.
    idle_when_empty: tuple[str, ...] = ()
    # Generator profiles on which a script's finding goes above the tier's ceiling.
    raised_on: tuple[RaisedOn, ...] = ()

    def __post_init__(self) -> None:
        if not _RULE_ID.fullmatch(self.id):
            raise ValueError(
                f"a rule id is an area prefix and three digits, such as TIM-004; got {self.id!r}"
            )
        require_text(self.statement, f"the statement of {self.id}")
        if one_line(self.statement) != self.statement:
            raise ValueError(f"the statement of {self.id} must be a single clean line")
        require_text(self.skill, f"the owning skill of {self.id}")
        self._require_consistent_check()
        self._require_consistent_override()
        self._require_consistent_evaluator()
        if not self.evidence and not self.rests_on:
            raise ValueError(
                f"{self.id} needs at least one evidence entry, or data to rest on in rests_on"
            )
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "rests_on", _references(self.rests_on, self.id))
        object.__setattr__(
            self, "applies_to", _distinct(self.applies_to, f"applies_to of {self.id}")
        )
        object.__setattr__(self, "modes", _distinct(self.modes, f"modes of {self.id}"))
        object.__setattr__(
            self,
            "idle_when_empty",
            _distinct(self.idle_when_empty, f"idle_when_empty of {self.id}"),
        )
        if self.idle_when_empty and self.check != REVIEWER:
            raise ValueError(
                f"{self.id} has the check {self.check!r}, so its check reads the parts itself; "
                f"only a rule checked by {REVIEWER!r} names idle_when_empty"
            )
        object.__setattr__(self, "raised_on", tuple(self.raised_on))
        self._require_consistent_raise()

    def _require_consistent_check(self) -> None:
        named = CHECK_NAME.fullmatch(self.check) is not None
        if not (named or self.check in (REVIEWER, NO_CHECK)):
            raise ValueError(
                f"the check of {self.id} is a name like group.check, {REVIEWER!r} or {NO_CHECK!r}; "
                f"got {self.check!r}"
            )
        if self.tier is Tier.STRUCTURAL and not named:
            raise ValueError(
                f"{self.id} is a structural invariant, so a script must be able to check it"
            )

    def _require_consistent_override(self) -> None:
        if self.tier in (Tier.CRAFT, Tier.TASTE) and self.override is not Override.WITH_REASON:
            raise ValueError(
                f"{self.id} is a {self.tier.value}, which the writer can always override "
                "with a reason"
            )

    def _require_consistent_evaluator(self) -> None:
        if self.evaluator is None:
            return
        if self.check != REVIEWER:
            raise ValueError(
                f"{self.id} has the check {self.check!r}, so no review pass judges it; "
                f"only a rule checked by {REVIEWER!r} names an evaluator"
            )
        if not isinstance(self.evaluator, str) or not _WORD.fullmatch(self.evaluator):
            raise ValueError(
                f"the evaluator of {self.id} is a lower case word joined by dashes; "
                f"got {self.evaluator!r}"
            )

    def _require_consistent_raise(self) -> None:
        if not self.raised_on:
            return
        # A judge never sees the brief's profile, so only a check run can raise a finding.
        if not self.runnable:
            raise ValueError(
                f"{self.id} has the check {self.check!r}, so no check run sees the profile; "
                "only a rule a script checks names raised_on"
            )
        _distinct([each.profile for each in self.raised_on], f"raised_on of {self.id}")
        for each in self.raised_on:
            if each.severity.rank <= self.tier.ceiling.rank:
                raise ValueError(
                    f"{self.id} is a {self.tier.value}, which gives "
                    f"{self.tier.ceiling.value} at most anyway; raised_on names only a harsher "
                    f"severity, not {each.severity.value} on {each.profile}"
                )
            if self.binds.model not in (None, each.profile):
                raise ValueError(
                    f"{self.id} is bound to the generator profile {self.binds.model}, "
                    f"so it never runs on {each.profile}"
                )

    @property
    def area(self) -> str:
        return AREAS[self.id[:3]]

    @property
    def runnable(self) -> bool:
        """Whether a script, not a reviewer, decides the rule."""
        return self.check not in (REVIEWER, NO_CHECK)

    def covers_family(self, family: str) -> bool:
        return not self.applies_to or family in self.applies_to

    def covers_mode(self, mode: Mode) -> bool:
        return not self.modes or mode in self.modes

    def ceiling_on(self, profile: str | None) -> Severity:
        """The harshest finding on a generator profile, named without its revision."""
        for each in self.raised_on:
            if each.profile == profile:
                return each.severity
        return self.tier.ceiling

    def as_dict(self) -> dict[str, object]:
        """The rule as it is written in the registry file; empty scope and binding are left out."""
        data: dict[str, object] = {
            "id": self.id,
            "tier": self.tier.value,
            "statement": self.statement,
            "check": self.check,
            "skill": self.skill,
            "override": self.override.value,
        }
        if self.evaluator is not None:
            data["evaluator"] = self.evaluator
        if self.applies_to:
            data["applies_to"] = list(self.applies_to)
        if self.modes:
            data["modes"] = [mode.value for mode in self.modes]
        if self.binds != Binds():
            data["binds"] = self.binds.as_dict()
        if self.raised_on:
            data["raised_on"] = {each.profile: each.severity.value for each in self.raised_on}
        if self.rests_on:
            data["rests_on"] = list(self.rests_on)
        if self.idle_when_empty:
            data["idle_when_empty"] = list(self.idle_when_empty)
        data["evidence"] = [entry.as_dict() for entry in self.evidence]
        return data

    def finding(
        self,
        message: str,
        quote: str,
        severity: Severity | None = None,
        *,
        profile: str | None = None,
    ) -> Finding:
        """A finding of this rule; its severity cannot pass the ceiling on the generator profile."""
        ceiling = self.ceiling_on(profile)
        chosen = ceiling if severity is None else severity
        if chosen.rank > ceiling.rank:
            where = "" if profile is None else f" on {profile}"
            raise ValueError(
                f"{self.id} is a {self.tier.value}, so a finding of it is "
                f"{ceiling.value} at most{where}, not {chosen.value}"
            )
        return Finding(
            rule=self.id,
            tier=self.tier.value,
            severity=chosen,
            message=message,
            quote=quote,
            skill=self.skill,
            status=Status.VERIFIED if self.runnable else Status.UNVERIFIED,
        )

    def finding_of(self, issue: Issue, profile: str | None = None) -> Finding:
        """The finding that an issue from this rule's check makes, at the ceiling on the profile
        or at the issue's own cap when that is milder.
        """
        ceiling = self.ceiling_on(profile)
        if issue.at_most is not None and issue.at_most.rank < ceiling.rank:
            ceiling = issue.at_most
        return replace(
            self.finding(issue.message, issue.quote, ceiling, profile=profile),
            path=issue.path,
            fix_kind=issue.fix_kind,
            suggested_fix=issue.suggested_fix,
        )

    def waived(self, finding: Finding, waiver: Waiver) -> Finding:
        """The finding with a waiver on record, if this rule can be overridden at all and the
        waiver may stand for a finding of its severity.
        """
        if finding.rule != self.id:
            raise ValueError(f"a finding of {finding.rule} cannot be waived through {self.id}")
        if self.override is not Override.WITH_REASON:
            raise ValueError(f"{self.id} cannot be overridden; fix the cause instead of waiving it")
        if not waiver.covers(finding.severity):
            raise ValueError(
                f"{self.id} found an error, which only the user waives; "
                "this waiver is not the user's"
            )
        return replace(finding, waiver=waiver)


def _references(values: Sequence[str], rule_id: str) -> tuple[str, ...]:
    kept = _distinct(values, f"rests_on of {rule_id}")
    for value in kept:
        if not _REFERENCE.fullmatch(value):
            raise ValueError(
                f"rests_on of {rule_id} names data as kind:id, a kind from {list(REFERENCE_KINDS)} "
                f"and then the id, such as rate:density.features; got {value!r}"
            )
    return kept


def _distinct(values: Sequence[T], what: str) -> tuple[T, ...]:
    kept = tuple(values)
    if len(set(kept)) != len(kept):
        raise ValueError(f"{what} lists the same entry twice: {list(kept)}")
    return kept


@dataclass(frozen=True)
class RuleQuery:
    """Filters for `RuleRegistry.select`; every field left unset keeps everything."""

    tier: Tier | None = None
    skill: str | None = None
    area: str | None = None
    family: str | None = None
    mode: Mode | None = None
    # Whether the brief names a series: False leaves out the canon rules, which need its bible.
    series: bool | None = None


@dataclass(frozen=True)
class RuleRegistry:
    families: tuple[str, ...]
    skills: tuple[str, ...]
    rules: tuple[Rule, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "families", _words(self.families, "families"))
        object.__setattr__(self, "skills", _words(self.skills, "skills"))
        object.__setattr__(self, "rules", tuple(self.rules))
        if not self.rules:
            raise ValueError("the registry needs at least one rule")
        self._require_ordered_unique_ids()
        for rule in self.rules:
            self._require_known_names(rule)
        self._require_one_rule_per_check()

    def _require_ordered_unique_ids(self) -> None:
        for before, after in zip(self.rules, self.rules[1:], strict=False):
            if before.id == after.id:
                raise ValueError(f"rule ids must be unique; {after.id} appears twice")
            if before.id > after.id:
                raise ValueError(
                    f"rules must be listed in id order; {after.id} comes after {before.id}"
                )

    def _require_known_names(self, rule: Rule) -> None:
        if rule.skill not in self.skills:
            raise ValueError(
                f"{rule.id} is owned by {rule.skill!r}, "
                f"which is not among the skills {list(self.skills)}"
            )
        for family in rule.applies_to:
            if family not in self.families:
                raise ValueError(
                    f"{rule.id} applies to {family!r}, "
                    f"which is not among the families {list(self.families)}"
                )

    def _require_one_rule_per_check(self) -> None:
        # A finding carries one rule id, so a check that served two rules could not say which.
        owners: dict[str, str] = {}
        for rule in (rule for rule in self.rules if rule.runnable):
            if rule.check in owners:
                raise ValueError(
                    f"the check {rule.check} is named by both {owners[rule.check]} and {rule.id}; "
                    "a check serves one rule"
                )
            owners[rule.check] = rule.id

    def as_dict(self) -> dict[str, object]:
        return {
            "families": list(self.families),
            "skills": list(self.skills),
            "rules": [rule.as_dict() for rule in self.rules],
        }

    def get(self, rule_id: str) -> Rule:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        raise ValueError(
            f"there is no rule {rule_id!r}; "
            f"the ids run from {self.rules[0].id} to {self.rules[-1].id}"
        )

    def select(self, query: RuleQuery | None = None) -> tuple[Rule, ...]:
        query = query or RuleQuery()
        self._require_known_filters(query)
        return tuple(rule for rule in self.rules if self._matches(rule, query))

    def _require_known_filters(self, query: RuleQuery) -> None:
        for label, value, known in (
            ("skill", query.skill, self.skills),
            ("family", query.family, self.families),
            ("area", query.area, tuple(AREAS.values())),
        ):
            if value is not None and value not in known:
                raise ValueError(f"unknown {label} {value!r}; choose from {list(known)}")

    @staticmethod
    def _matches(rule: Rule, query: RuleQuery) -> bool:
        return (
            (query.tier is None or rule.tier is query.tier)
            and (query.skill is None or rule.skill == query.skill)
            and (query.area is None or rule.area == query.area)
            and (query.family is None or rule.covers_family(query.family))
            and (query.mode is None or rule.covers_mode(query.mode))
            and (query.series is not False or rule.area != CANON_AREA)
        )

    def scripted_checks(self) -> frozenset[str]:
        """The names of the checks a script runs for some rule."""
        return frozenset(rule.check for rule in self.rules if rule.runnable)

    def evidence_entries(self) -> Iterator[tuple[Rule, Evidence]]:
        for rule in self.rules:
            for entry in rule.evidence:
                yield rule, entry


def _words(values: Collection[str], what: str) -> tuple[str, ...]:
    kept = tuple(values)
    if not kept:
        raise ValueError(f"the registry needs at least one entry in {what}")
    for value in kept:
        if not _WORD.fullmatch(value):
            raise ValueError(f"{what} are lower case words joined by dashes; got {value!r}")
    return _distinct(kept, what)
