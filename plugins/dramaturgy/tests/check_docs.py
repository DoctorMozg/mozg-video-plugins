"""Evaluators that return what a test says, and the baseline of the checks not built yet."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.check_names import group_of
from dramakit.check_registry import IMPLEMENTED
from dramakit.findings import Issue
from dramakit.rules import RuleRegistry
from dramakit.subject import Evaluator, Subject, Unavailable

# The place and the quoted text harbour-morning records its waiver for.
HARBOUR_WAIVED_PATH = "shots"
HARBOUR_WAIVED_QUOTE = "shots[].planned_s is 4, 4, 4, 4, so no length was chosen for its beat"


def waived_issue(make_issue: Callable[..., Issue], **changes: object) -> Issue:
    """The issue the waiver of harbour-morning covers; `changes` are those of `make_issue`."""
    return make_issue(**{"path": HARBOUR_WAIVED_PATH, "quote": HARBOUR_WAIVED_QUOTE, **changes})


def finds_nothing(subject: Subject) -> list[Issue]:
    return []


def finds(*issues: Issue) -> Evaluator:
    return lambda subject: list(issues)


def lacks(reason: str) -> Evaluator:
    """An evaluator that cannot run, as one without the data it reads would say."""

    def evaluate(subject: Subject) -> list[Issue]:
        raise Unavailable(reason)

    return evaluate


def breaks(subject: Subject) -> list[Issue]:
    raise RuntimeError("a bug in the check")


def declared_in(registry: RuleRegistry, group: str) -> frozenset[str]:
    """The checks of a group that the rules of a registry name."""
    return frozenset(name for name in registry.scripted_checks() if group_of(name) == group)


def not_built_in(registry: RuleRegistry, group: str) -> frozenset[str]:
    """The checks of a group that a rule names and the code does not have yet."""
    return declared_in(registry, group) - IMPLEMENTED
