"""The review pass that judges each reviewer rule of the shipped registry."""

from __future__ import annotations

from collections import Counter

from dramakit.rules import REVIEWER, RuleRegistry

# The plugin design names six evaluators; the script doctor is the pass called `general`.
# The cut pass came later, for the bound cut, and the canon pass for an episode of a series.
DESIGN_EVALUATORS = {
    "canon",
    "cut",
    "general",
    "pacing",
    "continuity",
    "theme-tone",
    "speakability",
    "generator-linter",
}


def judged_by(registry: RuleRegistry) -> Counter[str | None]:
    return Counter(rule.evaluator for rule in registry.rules if rule.check == REVIEWER)


class TestShippedEvaluators:
    def test_every_rule_that_a_reviewer_decides_names_the_pass_that_judges_it(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert judged_by(shipped_registry)[None] == 0

    def test_the_passes_named_are_those_of_the_design(self, shipped_registry: RuleRegistry) -> None:
        assert set(judged_by(shipped_registry)) <= DESIGN_EVALUATORS

    def test_no_evaluator_of_the_design_is_left_without_a_rule(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert set(judged_by(shipped_registry)) == DESIGN_EVALUATORS

    def test_no_rule_that_a_script_decides_names_a_pass(
        self, shipped_registry: RuleRegistry
    ) -> None:
        assert [
            rule.id
            for rule in shipped_registry.rules
            if rule.check != REVIEWER and rule.evaluator is not None
        ] == []
