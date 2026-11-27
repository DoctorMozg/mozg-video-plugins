"""PKG-001: the package fits the production-package contract, member by member."""

from __future__ import annotations

import logging

from dramakit.contract_schema import Problem, bundled_contract, pinned_version
from dramakit.findings import Issue
from dramakit.package_inputs import read_source
from dramakit.package_loader import reads_version
from dramakit.subject import Subject

LOG = logging.getLogger(__name__)

CONTRACT = "production-package"
# A problem with the document as a whole has no path of its own.
WHOLE_DOCUMENT = "$"


def schema(subject: Subject) -> list[Issue]:
    """Every place where the package file breaks the contract, in the order the contract states."""
    document = _as_bundled_version(read_source(subject).document)
    problems = bundled_contract(CONTRACT).validate(document)
    LOG.debug("%s: %d breaks of the contract", subject.package.package_id, len(problems))
    return [_issue(problem) for problem in problems]


def _as_bundled_version(document: object) -> object:
    """A package of an earlier minor that is still read is held to the contract as of now."""
    found = document.get("contract_version") if isinstance(document, dict) else None
    if not isinstance(document, dict) or not isinstance(found, str) or not reads_version(found):
        return document
    # Every field of 0.1 means the same in 0.2, so only the pinned version would differ.
    return {**document, "contract_version": pinned_version(CONTRACT)}


def _issue(problem: Problem) -> Issue:
    path = problem.path or WHOLE_DOCUMENT
    return Issue(
        path,
        f"Breaks the contract: {problem.message}",
        f"{path} breaks {problem.keyword} ({problem.schema_path} of the {CONTRACT} contract)",
    )
