"""Runs the listing checks of the rules on one listing and sorts out the ones that did not run."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from pubkit.errors import CheckError, Unavailable
from pubkit.findings import Finding
from pubkit.listing_subject import ListingEvaluator, ListingSubject
from pubkit.rules import RuleRegistry

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckRef:
    rule: str
    check: str

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "check": self.check}


@dataclass(frozen=True)
class Skipped:
    """A check that lacked its data, with the reason."""

    rule: str
    check: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"rule": self.rule, "check": self.check, "reason": self.reason}


@dataclass(frozen=True)
class ListingRun:
    findings: tuple[Finding, ...]
    ran: tuple[CheckRef, ...]
    skipped: tuple[Skipped, ...]


def run_listing_checks(
    registry: RuleRegistry, evaluators: Mapping[str, ListingEvaluator], subject: ListingSubject
) -> ListingRun:
    """Every check of the rules of the listing area, in the order of the rules. A check that lacks
    its data is skipped with the reason; one that breaks ends the run, since it is a bug."""
    findings: list[Finding] = []
    ran: list[CheckRef] = []
    skipped: list[Skipped] = []
    for rule in registry.rules:
        if not rule.runnable:
            continue
        evaluator = evaluators.get(rule.check)
        if evaluator is None:
            raise CheckError(
                f"{rule.id} names the check {rule.check}, which the code does not have; "
                "this is a bug in the plugin"
            )
        try:
            issues = evaluator(subject)
        except Unavailable as missing:
            LOG.debug("%s is skipped on %s: %s", rule.id, subject.listing.listing_id, missing)
            skipped.append(Skipped(rule.id, rule.check, str(missing)))
            continue
        except Exception as error:
            LOG.exception("the check %s of %s failed", rule.check, rule.id)
            raise CheckError(
                f"the check {rule.check} of {rule.id} failed on {subject.listing.listing_id} "
                f"with {type(error).__name__}: {error}; this is a bug in the plugin"
            ) from error
        ran.append(CheckRef(rule.id, rule.check))
        findings.extend(rule.finding_of(issue) for issue in issues)
    LOG.info(
        "%s: %d listing checks ran and found %d faults, %d skipped",
        subject.listing.listing_id,
        len(ran),
        len(findings),
        len(skipped),
    )
    return ListingRun(tuple(findings), tuple(ran), tuple(skipped))
