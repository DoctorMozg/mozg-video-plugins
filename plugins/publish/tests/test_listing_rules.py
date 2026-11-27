"""The rules of the listing: what the registry holds and how the checks line up with them."""

from __future__ import annotations

import pytest
from pubkit.check_listing import EVALUATORS as LISTING_EVALUATORS
from pubkit.rules import EvidenceKind, Override, Rule, RuleRegistry, Tier

SCRIPTED_IDS = [f"LST-{number:03d}" for number in (*range(1, 15), 16)]


@pytest.fixture
def listing_rules(shipped_registry: RuleRegistry) -> list[Rule]:
    return list(shipped_registry.rules)


class TestTheFamily:
    def test_fifteen_scripted_rules_in_order(self, listing_rules: list[Rule]) -> None:
        assert [rule.id for rule in listing_rules if rule.runnable] == SCRIPTED_IDS

    def test_the_skill_that_writes_listings_owns_them(self, listing_rules: list[Rule]) -> None:
        assert {rule.skill for rule in listing_rules} == {"publish-listing"}

    def test_every_scripted_rule_names_a_check_and_every_check_has_a_rule(
        self, listing_rules: list[Rule]
    ) -> None:
        assert {rule.check for rule in listing_rules if rule.runnable} == set(LISTING_EVALUATORS)

    def test_the_platform_limits_are_structural_and_the_taste_rules_are_craft(
        self, listing_rules: list[Rule]
    ) -> None:
        tiers = {rule.check.partition(".")[2]: rule.tier for rule in listing_rules if rule.runnable}

        assert {name for name, tier in tiers.items() if tier is Tier.STRUCTURAL} == {
            "title_limit",
            "description_bytes",
            "tags_limit",
            "caption_limit",
            "hashtags",
            "chapters",
            "targets",
            "ai_toggles",
        }
        assert {name for name, tier in tiers.items() if tier is Tier.CRAFT} == {
            "engagement_bait",
            "ai_tone",
            "clickbait",
            "grounding",
            "stray_latin",
            "series_sameness",
            "call_to_action",
        }

    def test_the_overrides_follow_the_tiers(self, listing_rules: list[Rule]) -> None:
        for rule in listing_rules:
            if not rule.runnable:
                continue
            expected = Override.NEVER if rule.tier is Tier.STRUCTURAL else Override.WITH_REASON
            assert rule.override is expected

    def test_a_platform_figure_is_vendor_evidence_that_nobody_has_run_yet(
        self, listing_rules: list[Rule]
    ) -> None:
        limits = [rule for rule in listing_rules if rule.tier is Tier.STRUCTURAL]

        for rule in limits:
            vendor = [each for each in rule.evidence if each.kind is EvidenceKind.VENDOR]
            assert vendor, rule.id
            assert all(each.verified_on is None for each in vendor), rule.id
