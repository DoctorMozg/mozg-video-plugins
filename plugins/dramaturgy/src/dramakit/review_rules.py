"""The rules a pass of the review judges: named by id on the command line, stated for the judge."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.rules import REVIEWER, Rule, RuleRegistry
from dramakit.text import require_str

LOG = logging.getLogger(__name__)


def named_rules(registry: RuleRegistry, ids: str) -> tuple[Rule, ...]:
    """The rules a comma separated list of ids names, in the order given. Every one must be a
    rule that a reviewer judges, and none may come twice: a pass answers a rule once.
    """
    named = [part.strip() for part in require_str(ids, "the list of rule ids").split(",")]
    wanted = [each for each in named if each]
    if not wanted:
        raise ValueError("no rule ids given; name the rules of the pass, such as SCR-009,SCR-029")
    twice = sorted({each for each in wanted if wanted.count(each) > 1})
    if twice:
        raise ValueError(f"the list names {', '.join(twice)} more than once")
    rules = tuple(registry.get(each) for each in wanted)
    for rule in rules:
        if rule.check != REVIEWER:
            raise ValueError(
                f"{rule.id} is decided by the check {rule.check}, not by a reviewer, "
                "so no judge answers it"
            )
    LOG.debug("a pass of %d rules: %s", len(rules), ", ".join(wanted))
    return rules


def statements_text(rules: Sequence[Rule]) -> str:
    """One line to a rule: its id, the highest severity its tier allows and its statement."""
    return "".join(
        f"{rule.id} ({rule.tier.ceiling.value} at most): {rule.statement}\n" for rule in rules
    )
