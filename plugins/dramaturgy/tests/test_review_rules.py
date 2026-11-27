"""Naming the rules of a pass on the command line, and stating them for the judge."""

from __future__ import annotations

import pytest
from dramakit.review_rules import named_rules, statements_text
from dramakit.rules import RuleRegistry
from review_docs import IDS
from review_docs import review_registry as review_registry  # the fixture


class TestNamedRules:
    def test_the_rules_come_back_in_the_order_the_list_gives(
        self, review_registry: RuleRegistry
    ) -> None:
        rules = named_rules(review_registry, "SCR-033,SCR-009")

        assert [rule.id for rule in rules] == ["SCR-033", "SCR-009"]

    @pytest.mark.parametrize("ids", ["SCR-009,SCR-029", " SCR-009 , SCR-029 ,", "SCR-009,,SCR-029"])
    def test_spaces_and_empty_places_in_the_list_are_ignored(
        self, review_registry: RuleRegistry, ids: str
    ) -> None:
        assert [rule.id for rule in named_rules(review_registry, ids)] == ["SCR-009", "SCR-029"]

    @pytest.mark.parametrize("ids", ["", ",", " , "])
    def test_a_list_that_names_nothing_is_refused(
        self, review_registry: RuleRegistry, ids: str
    ) -> None:
        with pytest.raises(ValueError, match="no rule ids given"):
            named_rules(review_registry, ids)

    def test_a_rule_the_registry_does_not_have_is_refused_with_its_id(
        self, review_registry: RuleRegistry
    ) -> None:
        with pytest.raises(ValueError, match="there is no rule 'SCR-999'"):
            named_rules(review_registry, "SCR-009,SCR-999")

    def test_a_rule_named_twice_is_refused(self, review_registry: RuleRegistry) -> None:
        with pytest.raises(ValueError, match="names SCR-029 more than once"):
            named_rules(review_registry, "SCR-029,SCR-009,SCR-029")

    @pytest.mark.parametrize("rule_id", ["TIM-009", "SHT-001"])
    def test_a_rule_a_script_decides_is_refused_with_its_check(
        self, review_registry: RuleRegistry, rule_id: str
    ) -> None:
        check = review_registry.get(rule_id).check

        with pytest.raises(ValueError, match=f"{rule_id} is decided by the check {check}"):
            named_rules(review_registry, f"SCR-009,{rule_id}")


class TestStatementsText:
    def test_each_rule_gets_a_line_with_the_ceiling_of_its_tier(
        self, review_registry: RuleRegistry
    ) -> None:
        text = statements_text(named_rules(review_registry, IDS))

        assert text.splitlines() == [
            "SCR-009 (error at most): Statement of SCR-009.",
            "SCR-029 (warning at most): Statement of SCR-029.",
            "SCR-033 (info at most): Statement of SCR-033.",
        ]

    def test_the_text_ends_with_a_line_break(self, review_registry: RuleRegistry) -> None:
        assert statements_text(named_rules(review_registry, "SCR-009")).endswith(".\n")

    def test_no_rules_make_no_text(self) -> None:
        assert statements_text([]) == ""
