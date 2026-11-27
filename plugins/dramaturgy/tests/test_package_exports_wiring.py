"""PKG-006 leaves faults only to checks that are registered and that no waiver can stand in for."""

from __future__ import annotations

import pytest
from dramakit.check_registry import EVALUATORS
from dramakit.package_exports import EARLIER
from dramakit.rules import Override, RuleRegistry

EVERY_EARLIER = sorted(check for check, _ in EARLIER)


class TestTheChecksItLeavesFaultsTo:
    @pytest.mark.parametrize(("check", "evaluator"), EARLIER)
    def test_each_is_a_check_the_registry_builds_under_that_name(
        self, check: str, evaluator: object
    ) -> None:
        assert EVALUATORS[check] is evaluator

    @pytest.mark.parametrize("check", EVERY_EARLIER)
    def test_each_belongs_to_a_rule_that_no_waiver_can_stand_in_for(
        self, shipped_registry: RuleRegistry, check: str
    ) -> None:
        rules = [rule for rule in shipped_registry.rules if rule.check == check]

        assert [rule.override for rule in rules] == [Override.NEVER]
