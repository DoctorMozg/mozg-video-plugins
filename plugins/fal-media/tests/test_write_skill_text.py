"""The skill text that sends a redraw to a prompt writer names real commands and agents."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from falkit.write_cli import WriteCommand
from falkit.write_profiles import WRITERS

SKILLS = Path(__file__).resolve().parents[1] / "skills"
RUN = SKILLS / "fal-run"
REFERENCE = (RUN / "references" / "writing-prompts.md").read_text(encoding="utf-8")
ACTIONS = ("brief", "check", "freeze", "list", "stats", "ab-report", "ab")


def mentioned_actions() -> set[str]:
    found: set[str] = set()
    for path in SKILLS.rglob("*.md"):
        found |= set(re.findall(r"falkit write (\w+)", path.read_text(encoding="utf-8")))
    return found


def test_the_run_skill_points_a_redraw_at_the_reference() -> None:
    text = (RUN / "SKILL.md").read_text(encoding="utf-8")

    assert "a redraw's prompt is written by an agent, `references/writing-prompts.md`" in text
    assert "`references/writing-prompts.md`:" in text


@pytest.mark.parametrize("action", ACTIONS)
def test_the_reference_covers_each_action_of_the_command(action: str) -> None:
    assert f"falkit write {action}" in REFERENCE


def test_every_action_the_skills_name_is_one_the_command_has() -> None:
    assert mentioned_actions() <= set(ACTIONS)


@pytest.mark.parametrize("writer", WRITERS)
def test_the_reference_names_both_writers(writer: str) -> None:
    assert f"fal-media:{writer}" in REFERENCE


def test_the_reference_says_what_stays_unmeasured_and_what_the_guard_gates() -> None:
    assert "UNTESTED" in REFERENCE
    assert "the guard's ask is what gates the spend" in REFERENCE


def test_the_command_has_exactly_the_actions_the_reference_covers() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    WriteCommand().add_arguments(parser)
    [group] = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]

    assert tuple(group.choices) == ACTIONS


PLAN_SKILL = (SKILLS / "fal-plan" / "SKILL.md").read_text(encoding="utf-8")
README = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
A_B_RESULT = "4 of 10 first looks passed for each arm over 20 H3 Max takes on 5 shots"


def test_the_plan_skill_does_not_dispatch_the_first_draft_writer_by_default() -> None:
    assert "does not dispatch a first-draft writer by default" in PLAN_SKILL
    assert A_B_RESULT in PLAN_SKILL


def test_the_reference_gives_the_comparison_result_and_keeps_the_redraw_writer() -> None:
    assert A_B_RESULT in REFERENCE
    assert "The writer of a redraw stays" in REFERENCE


def test_the_readme_row_cites_the_tie() -> None:
    assert A_B_RESULT in README
