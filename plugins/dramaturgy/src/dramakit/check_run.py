"""Runs the checks of the rules that hold for a package and sorts out those that did not run."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from dramakit.catalog import Catalog
from dramakit.check_names import group_of
from dramakit.decisions import (
    Canon,
    Decision,
    DecisionBook,
    DecisionKey,
    decision_of_recorded,
    not_the_users_note,
    reopened_note,
)
from dramakit.errors import CheckError, DramaError
from dramakit.evidence import Binds
from dramakit.findings import Finding
from dramakit.footage_files import FileFacts
from dramakit.fountain import Script
from dramakit.ordering import in_reading_order
from dramakit.package import PACKAGE_LAYOUT, Brief, Package
from dramakit.package_artifact import Artifact
from dramakit.package_places import canonical_path
from dramakit.package_source import PackageSource
from dramakit.rules import Override, Rule, RuleQuery, RuleRegistry
from dramakit.series_subject import CanonFacts
from dramakit.stages import Stage, due_at
from dramakit.subject import Evaluator, Subject, Unavailable, profile_name

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckRef:
    """A check and the rule it serves."""

    rule: str
    check: str

    @property
    def group(self) -> str:
        return group_of(self.check)

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "check": self.check, "group": self.group}


@dataclass(frozen=True)
class Skipped:
    """A check that holds for the package but could not run on it, and why."""

    rule: str
    check: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "check": self.check, "reason": self.reason}


@dataclass(frozen=True)
class CheckInputs:
    """What a run gets beside the package: what the command read, and how far the package goes."""

    # None only for a run that stops before the stage that writes the script.
    script: Script | None = None
    # The groups to run; None runs all.
    groups: Collection[str] | None = None
    files: FileFacts | None = None
    source: PackageSource | None = None
    artifact: Artifact | None = None
    # The stage the package is written up to; None means the whole package.
    stage: Stage | None = None
    # The canon of the series the brief names; None for a package that is no episode.
    canon: CanonFacts | None = None

    def __post_init__(self) -> None:
        if self.stage is None and self.script is None:
            raise ValueError("a run on the whole package needs its script")


@dataclass(frozen=True)
class CheckRun:
    """What one run found, and which checks it ran, skipped or could not run yet."""

    findings: tuple[Finding, ...]
    ran: tuple[CheckRef, ...]
    not_built: tuple[CheckRef, ...]
    skipped: tuple[Skipped, ...]
    notes: tuple[str, ...]
    # The stage the run stopped at, and the rules of the stages after it, which it left out.
    stage: str | None = None
    later: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checker:
    """Runs the evaluators the code has for the rules of a registry, on one package at a time."""

    registry: RuleRegistry
    catalog: Catalog
    evaluators: Mapping[str, Evaluator]

    def run(self, package: Package, inputs: CheckInputs) -> CheckRun:
        """Runs the checks of the groups in `inputs` (all when None) that hold for the brief of the
        package. A check that is not built, is bound to something else or lacks data is reported,
        not run; so is one that reads a part not written yet, and a rule of a stage after the one
        in `inputs` is only counted, as its stage has not run.
        """
        wanted = self._wanted_groups(inputs.groups)
        brief = package.brief
        self._require_known_family(package)
        due, later = _split_by_stage(self._rules_in_scope(brief, wanted), inputs.stage)
        subject = Subject(
            package,
            inputs.script,
            self.catalog,
            inputs.files,
            inputs.source,
            self._judged(),
            inputs.artifact,
            self._scheduled(due, brief),
            canon=inputs.canon,
        )
        findings: list[Finding] = []
        ran: list[CheckRef] = []
        not_built: list[CheckRef] = []
        skipped: list[Skipped] = []
        profile = profile_name(brief.generator_profile)
        for rule in due:
            ref = CheckRef(rule.id, rule.check)
            evaluator = self.evaluators.get(rule.check)
            if evaluator is None:
                not_built.append(ref)
                continue
            mismatch = _bound_elsewhere(rule.binds, brief)
            if mismatch is not None:
                LOG.debug("%s is skipped on %s: %s", rule.id, package.package_id, mismatch)
                skipped.append(Skipped(rule.id, rule.check, mismatch))
                continue
            try:
                issues = evaluator(subject)
            except Unavailable as missing:
                LOG.debug("%s is skipped on %s: %s", rule.id, package.package_id, missing)
                skipped.append(Skipped(rule.id, rule.check, str(missing)))
                continue
            except Exception as error:
                LOG.exception("the check %s of %s failed", rule.check, rule.id)
                raise CheckError(
                    f"the check {rule.check} of {rule.id} failed on {package.package_id} with "
                    f"{type(error).__name__}: {error}; this is a bug in the plugin"
                ) from error
            ran.append(ref)
            findings.extend(rule.finding_of(issue, profile) for issue in issues)
        standing, notes = self._with_waivers(findings, package)
        drift = None if inputs.canon is None else inputs.canon.drift()
        if drift is not None:
            notes.insert(0, drift)
        LOG.info(
            "%s: %d checks ran and found %d faults, %d skipped, %d not built yet, %d left for "
            "later stages",
            package.package_id,
            len(ran),
            len(standing),
            len(skipped),
            len(not_built),
            len(later),
        )
        return CheckRun(
            findings=tuple(in_reading_order(standing, PACKAGE_LAYOUT)),
            ran=tuple(ran),
            not_built=tuple(not_built),
            skipped=tuple(skipped),
            notes=tuple(notes),
            stage=None if inputs.stage is None else inputs.stage.name,
            later=tuple(rule.id for rule in later),
        )

    def _judged(self) -> frozenset[str]:
        return frozenset(rule.id for rule in self.registry.rules if not rule.runnable)

    def _scheduled(self, due: list[Rule], brief: Brief) -> frozenset[str]:
        """The checks of the due rules that are built and not bound to something else."""
        return frozenset(
            rule.check
            for rule in due
            if rule.check in self.evaluators and _bound_elsewhere(rule.binds, brief) is None
        )

    def groups(self) -> tuple[str, ...]:
        """The groups of the checks the registry declares, in alphabetical order."""
        return tuple(
            sorted({group_of(rule.check) for rule in self.registry.rules if rule.runnable})
        )

    def _wanted_groups(self, groups: Collection[str] | None) -> frozenset[str] | None:
        if groups is None:
            return None
        known = self.groups()
        unknown = sorted(set(groups) - set(known))
        if unknown:
            raise ValueError(f"unknown check group {unknown[0]!r}; choose from {list(known)}")
        return frozenset(groups)

    def _require_known_family(self, package: Package) -> None:
        family = package.brief.family
        if family not in self.catalog.families.names:
            raise DramaError(
                f"the brief of {package.package_id} names the family {family!r}, which the plugin "
                f"has no parameters for; the families are {list(self.catalog.families.names)}"
            )

    def _rules_in_scope(self, brief: Brief, groups: frozenset[str] | None) -> list[Rule]:
        selected = self.registry.select(
            RuleQuery(family=brief.family, mode=brief.mode, series=brief.series is not None)
        )
        return [
            rule
            for rule in selected
            if rule.runnable and (groups is None or group_of(rule.check) in groups)
        ]

    def _with_waivers(
        self, findings: list[Finding], package: Package
    ) -> tuple[list[Finding], list[str]]:
        """The findings, those with a waiver on record for their rule, place and quoted text
        marked as waived, and what to tell about the waivers that cannot be used or have lapsed.
        A place is the same whether the finding gives a position and the record the id of the item.
        """
        rules = {rule.id: rule for rule in self.registry.rules}
        canon = _canonical_in(package)
        usable: list[Decision] = []
        notes: list[str] = []
        for entry in package.tail.findings:
            if entry.waiver is None:
                continue
            rule = rules.get(entry.rule)
            if rule is None:
                notes.append(f"the package records a waiver for {entry.rule}, which is no rule")
            elif rule.override is not Override.WITH_REASON:
                notes.append(
                    f"the package records a waiver for {rule.id}, which cannot be overridden; "
                    "its findings stand"
                )
            elif (decision := decision_of_recorded(entry, canon)) is None:
                notes.append(
                    f"the package records a waiver for {rule.id} that names no path or quotes "
                    "nothing, so it covers no finding"
                )
            else:
                usable.append(decision)
        book = DecisionBook(usable)
        marked: list[Finding] = []
        for finding in findings:
            key = DecisionKey.of(finding.rule, finding.path, finding.quote, canon)
            decision = None if key is None else book.standing(key)
            if decision is not None and decision.waiver is not None:
                if decision.waiver.covers(finding.severity):
                    marked.append(rules[finding.rule].waived(finding, decision.waiver))
                    continue
                LOG.info(
                    "%s at %s: the %s is not the user's, so the error stands",
                    finding.rule,
                    finding.path,
                    decision.label,
                )
                notes.append(not_the_users_note(finding.rule, str(finding.path), decision.waiver))
                marked.append(finding)
                continue
            lapsed = None if key is None else book.reopened(key)
            if lapsed is not None:
                LOG.info(
                    "%s at %s: the %s no longer applies", finding.rule, finding.path, lapsed.label
                )
                notes.append(reopened_note(finding.rule, str(finding.path), lapsed))
            marked.append(finding)
        return marked, notes


def _canonical_in(package: Package) -> Canon:
    """The canonical form of a path in this package. A place in a part not written yet is left as
    written: no finding of a run that stops before the part is written lies there.
    """

    def canon(path: str) -> str:
        try:
            return canonical_path(path, package)
        except Unavailable:
            return path

    return canon


def _split_by_stage(rules: list[Rule], stage: Stage | None) -> tuple[list[Rule], list[Rule]]:
    """The rules whose stage is at or before `stage`, and those left for the stages after it."""
    due: list[Rule] = []
    later: list[Rule] = []
    for rule in rules:
        (due if stage is None or due_at(stage, rule.skill) else later).append(rule)
    return due, later


def _bound_elsewhere(binds: Binds, brief: Brief) -> str | None:
    """Why a rule measured on another model, voice or language does not apply, or None."""
    reasons: list[str] = []
    for label, wanted, used in (
        ("generator profile", binds.model, profile_name(brief.generator_profile)),
        ("voice profile", binds.voice, profile_name(brief.voice_profile)),
    ):
        if wanted is not None and used != wanted:
            reasons.append(
                f"bound to the {label} {wanted}; "
                + (f"the brief uses {used}" if used else f"the brief names no {label}")
            )
    if binds.language is not None and brief.language != binds.language:
        reasons.append(
            f"bound to the language {binds.language}; the brief is written in {brief.language}"
        )
    return "; ".join(reasons) or None
