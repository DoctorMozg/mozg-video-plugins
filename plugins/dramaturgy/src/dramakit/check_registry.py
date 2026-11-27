"""Every check the code can run, by the name a rule gives it, gathered from one module a group."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit import (
    check_budget,
    check_canon,
    check_cut,
    check_footage,
    check_fountain,
    check_ledger,
    check_package,
    check_plan,
    check_speech,
    check_vocab,
)
from dramakit.check_names import CHECK_NAME
from dramakit.subject import Evaluator

# A group is the part of a check name before the dot; each has a module that lists its checks.
GROUPS: Mapping[str, Mapping[str, Evaluator]] = MappingProxyType(
    {
        "fountain": check_fountain.EVALUATORS,
        "speech": check_speech.EVALUATORS,
        "budget": check_budget.EVALUATORS,
        "vocab": check_vocab.EVALUATORS,
        "plan": check_plan.EVALUATORS,
        "ledger": check_ledger.EVALUATORS,
        "footage": check_footage.EVALUATORS,
        "package": check_package.EVALUATORS,
        "cut": check_cut.EVALUATORS,
        "canon": check_canon.EVALUATORS,
    }
)


def gather(groups: Mapping[str, Mapping[str, Evaluator]]) -> Mapping[str, Evaluator]:
    """All the evaluators; a check filed under a group other than the one in its name is refused."""
    gathered: dict[str, Evaluator] = {}
    for group, evaluators in groups.items():
        for name, evaluator in evaluators.items():
            found = CHECK_NAME.fullmatch(name)
            if found is None or found["group"] != group:
                raise ValueError(
                    f"the check {name!r} is listed by the group {group!r}, but a check name is "
                    f"the group, a dot and the check, such as {group}.example"
                )
            gathered[name] = evaluator
    return MappingProxyType(gathered)


EVALUATORS: Mapping[str, Evaluator] = gather(GROUPS)

IMPLEMENTED = frozenset(EVALUATORS)
