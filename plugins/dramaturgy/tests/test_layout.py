"""What the plugin folder holds and what it must not hold."""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from dramakit.evidence import Evidence
from dramakit.families import Families
from dramakit.names import NameSet
from dramakit.profiles import Profiles
from dramakit.rates import RatePack
from dramakit.rules import AREAS, REVIEWER, RuleRegistry

PLUGIN = Path(__file__).resolve().parents[1]
# The changelog spells the number of rule areas as a word.
NUMBER_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


class Counts(NamedTuple):
    """The items of a data file, the evidence entries behind them and how many are untested."""

    items: int
    entries: int
    untested: int

    @property
    def evidence(self) -> str:
        return f"{self.entries} evidence entries, {self.untested} of them `UNTESTED`"

    @property
    def dated_evidence(self) -> str:
        return f"{self.entries} dated evidence entries, {self.untested} of them `UNTESTED`"


def counted(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def count(items: int, entries: Iterable[Evidence]) -> Counts:
    kept = list(entries)
    return Counts(items, len(kept), sum(entry.verified_on is None for entry in kept))


@pytest.fixture(scope="module")
def manifest() -> dict[str, Any]:
    data = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


class TestLayout:
    # Nothing here needs a server; bin/ holds the launcher, which runs nothing on its own.
    def test_the_plugin_ships_no_mcp_server(self) -> None:
        assert not (PLUGIN / ".mcp.json").exists()

    def test_the_only_hook_refreshes_the_review_page_after_a_tool_call(self) -> None:
        found = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]

        assert list(found) == ["PostToolUse"]
        [group] = found["PostToolUse"]
        [hook] = group["hooks"]
        assert "args" not in hook
        assert shlex.split(hook["command"]) == [
            "python3",
            "-I",
            "-B",
            "${CLAUDE_PLUGIN_ROOT}/hooks/refresh.py",
        ]
        assert "onFailure" not in hook
        assert sorted(p.name for p in (PLUGIN / "hooks").iterdir()) == ["hooks.json", "refresh.py"]

    @pytest.mark.parametrize(
        "path",
        [
            ".claude-plugin/plugin.json",
            "README.md",
            "CHANGELOG.md",
            "data/rules.json",
            "data/rates/en.json",
            "data/families.json",
            "data/profiles/seedance-2.5.json",
            "data/profiles/eleven_v3.json",
            "data/names.json",
            "src/dramakit/__main__.py",
            "bin/dramakit",
            "bin/_dramakit_run.py",
        ],
    )
    def test_the_files_a_user_and_a_skill_rely_on_exist(self, path: str) -> None:
        assert (PLUGIN / path).is_file()


class TestManifest:
    def test_it_names_the_plugin_and_its_licence(self, manifest: dict[str, Any]) -> None:
        assert (manifest["name"], manifest["license"]) == ("dramaturgy", "Apache-2.0")

    def test_the_version_is_three_numbers(self, manifest: dict[str, Any]) -> None:
        assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", manifest["version"])

    def test_the_readme_states_the_version_of_the_manifest(self, manifest: dict[str, Any]) -> None:
        readme = (PLUGIN / "README.md").read_text(encoding="utf-8")

        assert f"Version {manifest['version']}" in readme

    def test_the_changelog_keeps_an_unreleased_section(self) -> None:
        changelog = (PLUGIN / "CHANGELOG.md").read_text(encoding="utf-8")

        assert changelog.startswith("# Changelog\n\n## Unreleased\n")


@pytest.fixture(scope="module")
def readme() -> str:
    return (PLUGIN / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def changelog() -> str:
    return (PLUGIN / "CHANGELOG.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def rule_counts(shipped_registry: RuleRegistry) -> Counts:
    entries = (entry for _, entry in shipped_registry.evidence_entries())
    return count(len(shipped_registry.rules), entries)


@pytest.fixture(scope="module")
def rate_counts(shipped_pack: RatePack) -> Counts:
    entries = (entry for _, entry in shipped_pack.evidence_entries())
    return count(len(shipped_pack.rates), entries)


@pytest.fixture(scope="module")
def family_counts(shipped_families: Families) -> Counts:
    entries = (entry for _, found in shipped_families.rows() for entry in found)
    return count(len(shipped_families.names), entries)


@pytest.fixture(scope="module")
def profile_counts(shipped_profiles: Profiles) -> Counts:
    entries = (entry for _, found in shipped_profiles.rows() for entry in found)
    return count(len(shipped_profiles.generators) + len(shipped_profiles.voices), entries)


@pytest.fixture(scope="module")
def name_counts(shipped_names: NameSet) -> Counts:
    entries = (entry for _, found in shipped_names.rows() for entry in found)
    return count(len(shipped_names.lists), entries)


class TestDocumentedNumbers:
    """The README and the changelog repeat counts of the shipped data, and must not drift."""

    def test_the_readme_counts_the_rules_and_their_evidence(
        self, readme: str, rule_counts: Counts
    ) -> None:
        stated = f"{rule_counts.items} rules, each with a tier, an owner skill and evidence; "

        assert stated + rule_counts.evidence in readme

    def test_the_changelog_counts_the_rules_and_their_evidence(
        self, changelog: str, rule_counts: Counts
    ) -> None:
        areas = f"{NUMBER_WORDS[len(AREAS)]} areas"
        stated = f"{rule_counts.items} rules over {areas} with tier, owner skill, check name, "

        assert stated + f"scope and {rule_counts.dated_evidence}" in changelog

    def test_the_readme_counts_the_rates_and_their_evidence(
        self, readme: str, rate_counts: Counts
    ) -> None:
        assert f"{rate_counts.items} English rates in " in readme
        assert rate_counts.evidence in readme

    def test_the_changelog_counts_the_rates_and_their_evidence(
        self, changelog: str, rate_counts: Counts
    ) -> None:
        assert f"{rate_counts.items} English rates (" in changelog
        assert rate_counts.dated_evidence in changelog

    def test_the_readme_counts_the_families_templates_and_facts_of_the_family_table(
        self, readme: str, shipped_families: Families, family_counts: Counts
    ) -> None:
        stated = (
            f"{len(shipped_families.names)} content families, "
            f"{len(shipped_families.templates)} structure templates and "
            f"{len(shipped_families.facts.facts)} facts with their sources; "
        )

        assert stated + family_counts.evidence in readme

    def test_the_readme_counts_the_profiles_and_their_evidence(
        self, readme: str, shipped_profiles: Profiles, profile_counts: Counts
    ) -> None:
        stated = (
            f"{counted(len(shipped_profiles.generators), 'generator profile')} and "
            f"{counted(len(shipped_profiles.voices), 'voice profile')} "
        )

        assert stated in readme
        assert profile_counts.evidence in readme

    def test_the_readme_counts_the_name_lists_and_their_evidence(
        self, readme: str, shipped_names: NameSet, name_counts: Counts
    ) -> None:
        assert f"{len(shipped_names.lists)} lists of the names that" in readme
        assert name_counts.evidence in readme

    def test_the_readme_names_every_family_and_template(
        self, readme: str, shipped_families: Families
    ) -> None:
        named = [*shipped_families.names, *(template.id for template in shipped_families.templates)]

        assert [name for name in named if f"`{name}`" not in readme] == []

    def test_the_readme_names_every_profile(self, readme: str, shipped_profiles: Profiles) -> None:
        profiles = [*shipped_profiles.generators, *shipped_profiles.voices]

        assert [p.name for p in profiles if f"`{p.name}`" not in readme] == []

    def test_the_readme_counts_the_scripted_checks_and_the_rules_a_reviewer_judges(
        self, readme: str, shipped_registry: RuleRegistry
    ) -> None:
        declared = len(shipped_registry.scripted_checks())
        reviewer = sum(rule.check == REVIEWER for rule in shipped_registry.rules)
        stated = (
            f"**{declared} scripted checks**, one for each rule a script decides, "
            f"and {reviewer} rules judged by a reviewer"
        )

        assert stated in readme
