"""Rule ids in the skills: each names a rule, and the skill that owns a rule cites it."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

import pytest
from dramakit.rules import RuleRegistry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
# A word character or a hyphen on either side makes the letters part of a longer token, not an id.
RULE_ID = re.compile(r"(?<![\w-])[A-Z]{3}-\d{3}(?![\w-])")
# The skills write a run of rules as "CHR-016 to CHR-020", which cites the ids between as well.
RULE_RUN = re.compile(r"(?<![\w-])([A-Z]{3})-(\d{3}) to \1-(\d{3})(?![\w-])")

Cited = Mapping[str, frozenset[str]]


def cited_ids(text: str) -> set[str]:
    ids = set(RULE_ID.findall(text))
    for area, first, last in RULE_RUN.findall(text):
        ids.update(f"{area}-{number:03d}" for number in range(int(first), int(last) + 1))
    return ids


@pytest.fixture(scope="module")
def cited() -> Cited:
    """Each rule id the skill texts cite, with the skills that cite it."""
    found: dict[str, set[str]] = {}
    for path in sorted(SKILLS.rglob("*.md")):
        skill = path.relative_to(SKILLS).parts[0]
        for rule_id in cited_ids(path.read_text(encoding="utf-8")):
            found.setdefault(rule_id, set()).add(skill)
    return {rule_id: frozenset(skills) for rule_id, skills in found.items()}


class TestWhatCountsAsCited:
    @pytest.mark.parametrize(
        ("text", "ids"),
        [
            ("SHT-034", {"SHT-034"}),
            ("(SHT-034), `SHT-035`.", {"SHT-034", "SHT-035"}),
            ("dramakit review rules SHT-005,TIM-010 out", {"SHT-005", "TIM-010"}),
            ("SHT-029 to SHT-032", {"SHT-029", "SHT-030", "SHT-031", "SHT-032"}),
            ("PKG-009 to PKG-011", {"PKG-009", "PKG-010", "PKG-011"}),
        ],
    )
    def test_ids_and_runs_are_cited(self, text: str, ids: set[str]) -> None:
        assert cited_ids(text) == ids

    @pytest.mark.parametrize(
        ("text", "ids"),
        [
            ("SHT-029 to CHR-032", {"SHT-029", "CHR-032"}),
            ("SHT-032 to SHT-029", {"SHT-029", "SHT-032"}),
            ("SHT-029 and SHT-032", {"SHT-029", "SHT-032"}),
        ],
    )
    def test_only_a_rising_run_in_one_area_cites_the_ids_between(
        self, text: str, ids: set[str]
    ) -> None:
        assert cited_ids(text) == ids

    @pytest.mark.parametrize(
        "text", ["XSHT-034", "SHT-0345", "SHT-34", "sht-034", "a-SHT-034", "SHT-034-b", "SHT_034"]
    )
    def test_a_longer_token_cites_nothing(self, text: str) -> None:
        assert cited_ids(text) == set()


class TestCitedRules:
    def test_every_skill_cites_a_rule(self, cited: Cited, shipped_registry: RuleRegistry) -> None:
        citing = {skill for skills in cited.values() for skill in skills}
        assert citing == set(shipped_registry.skills)

    def test_every_cited_id_is_a_rule(self, cited: Cited, shipped_registry: RuleRegistry) -> None:
        known = {rule.id for rule in shipped_registry.rules}
        assert sorted(set(cited) - known) == []

    def test_every_rule_is_cited_by_its_owner(
        self, cited: Cited, shipped_registry: RuleRegistry
    ) -> None:
        uncited = [
            rule.id
            for rule in shipped_registry.rules
            if rule.skill not in cited.get(rule.id, frozenset())
        ]
        assert uncited == []
