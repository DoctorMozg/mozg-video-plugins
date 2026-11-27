"""What a package check needs from the run beyond the typed package, or why it cannot run."""

from __future__ import annotations

from dramakit.package import RecordedFinding
from dramakit.package_artifact import Artifact
from dramakit.package_source import PackageSource
from dramakit.subject import Subject, Unavailable


def read_source(subject: Subject) -> PackageSource:
    """The package file as JSON and the hash of its script file, read by the command."""
    if subject.source is None:
        raise Unavailable("the run did not hand the checks the package file and the script file")
    return subject.source


def read_artifact(subject: Subject) -> Artifact:
    """What a reviewer reads of the package: the package file without its tail, and the script."""
    if subject.artifact is None:
        raise Unavailable("the run did not hand the checks what a reviewer reads of the package")
    return subject.artifact


def judged_rules(subject: Subject) -> frozenset[str]:
    """The ids of the rules that a reviewer decides, as the registry of the run has them."""
    if subject.judged is None:
        raise Unavailable("the run did not say which rules a reviewer decides")
    return subject.judged


def reviewed_findings(subject: Subject) -> list[tuple[int, RecordedFinding]]:
    """The findings of the tail that a reviewer wrote, each with its place in the list. A package
    that records none has no quote to hold to its text.
    """
    judged = judged_rules(subject)
    reviewed = [
        (index, recorded)
        for index, recorded in enumerate(subject.package.tail.findings)
        if recorded.rule in judged
    ]
    if not reviewed:
        raise Unavailable(
            "the package records no finding of a rule that a reviewer decides, so there is no "
            "quote to hold to its text"
        )
    return reviewed
