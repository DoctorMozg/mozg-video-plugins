"""The plugin's skills as a set: what the entry skill routes to, who starts which, init's rules."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import PLUGIN_ROOT
from dvrkit.init_plan import allow_rules

SKILLS = PLUGIN_ROOT / "skills"
ENTRY = "resolve-entry"
USER_ONLY = "resolve-init"
_SKILL_NAME = re.compile(r"`(resolve-[a-z0-9-]+)`")
_BACKTICKED = re.compile(r"`([^`\n]+)`")


def skill_names() -> list[str]:
    return sorted(folder.name for folder in SKILLS.iterdir() if folder.is_dir())


def frontmatter(name: str) -> dict[str, str]:
    lines = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "---"
    fields: dict[str, str] = {}
    for line in lines[1 : lines.index("---", 1)]:
        key, _, value = line.partition(": ")
        fields[key] = value
    return fields


def routed_skills() -> set[str]:
    """The skills named in the Skill column of the entry skill's routing table."""
    lines = (SKILLS / ENTRY / "SKILL.md").read_text(encoding="utf-8").splitlines()
    start = lines.index("### Routing")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("#"))
    found: set[str] = set()
    for line in lines[start:end]:
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            found.update(_SKILL_NAME.findall(cells[-1]))
    return found


class TestRouter:
    def test_every_skill_the_entry_skill_routes_to_exists(self) -> None:
        assert routed_skills() <= set(skill_names())

    def test_every_other_skill_is_reachable_from_the_entry_skill(self) -> None:
        assert set(skill_names()) - {ENTRY} == routed_skills()

    def test_the_entry_skill_is_not_routed_to_itself(self) -> None:
        assert ENTRY not in routed_skills()


class TestWhoStartsWhat:
    def test_only_the_setup_skill_is_kept_from_the_model(self) -> None:
        hidden = [
            n for n in skill_names() if frontmatter(n).get("disable-model-invocation") == "true"
        ]
        assert hidden == [USER_ONLY]

    @pytest.mark.parametrize("name", [n for n in skill_names() if n != USER_ONLY])
    def test_the_other_skills_say_nothing_about_invocation(self, name: str) -> None:
        assert "disable-model-invocation" not in frontmatter(name)

    def test_the_entry_skill_tells_the_model_never_to_start_the_setup_skill(self) -> None:
        text = (SKILLS / ENTRY / "SKILL.md").read_text(encoding="utf-8")
        assert "the model never starts it" in text


class TestInitReference:
    @staticmethod
    def listed_rules(path: Path) -> set[str]:
        """The rules a file names; an `mcp__` one counts, though the tool adds none."""
        tokens = _BACKTICKED.findall(path.read_text(encoding="utf-8"))
        return {t for t in tokens if t.startswith(("mcp__", "Bash("))}

    def test_the_rules_the_page_lists_are_the_rules_the_tool_adds(self) -> None:
        page = SKILLS / USER_ONLY / "references" / "items.md"
        assert self.listed_rules(page) == set(allow_rules())

    def test_the_skill_itself_names_no_rule_that_could_drift(self) -> None:
        assert self.listed_rules(SKILLS / USER_ONLY / "SKILL.md") == set()
