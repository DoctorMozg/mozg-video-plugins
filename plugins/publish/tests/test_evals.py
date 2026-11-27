"""The eval cases of the plugin and the definition of its judge."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
CASES = sorted((PLUGIN / "evals").glob("*/case.yaml"))
AGENT = PLUGIN / "agents" / "listing-judge.md"
PICK_AGENT = PLUGIN / "agents" / "listing-pick.md"
SKILL = "publish-listing"
TOP_KEYS = {"schema_version", "name", "description", "tags", "runs", "execution", "graders"}
EXECUTION_KEYS = {"prompt", "max_turns", "timeout_seconds", "allowed_tools"}


def read_case(path: Path) -> dict[str, object]:
    # PyYAML has no stubs in this repository and the plugin never imports it at run time.
    case = importlib.import_module("yaml").safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(case, dict)
    return case


def kind(path: Path) -> str:
    return path.parent.name.split("-")[1]


def of_kind(name: str) -> list[Path]:
    return [path for path in CASES if kind(path) == name]


class TestTheCases:
    @pytest.mark.parametrize("path", CASES, ids=lambda path: path.parent.name)
    def test_a_case_is_sound(self, path: Path) -> None:
        case = read_case(path)

        assert set(case) <= TOP_KEYS
        assert case["name"] == path.parent.name
        assert case["tags"][0] == SKILL  # type: ignore[index]
        assert set(case["execution"]) <= EXECUTION_KEYS  # type: ignore[call-overload]
        assert case["execution"]["allowed_tools"] == ["Skill"]  # type: ignore[index]

    def test_the_skill_has_its_positives_its_near_misses_and_its_traps(self) -> None:
        assert len(of_kind("positive")) >= 3
        assert len(of_kind("negative")) >= 2
        assert path_of("trap-1") in CASES

    @pytest.mark.parametrize("path", of_kind("positive"), ids=lambda path: path.parent.name)
    def test_a_positive_wants_the_skill_to_fire(self, path: Path) -> None:
        graders = read_case(path)["graders"]

        assert [each["tool"] for each in graders] == ["Skill"]  # type: ignore[attr-defined]
        assert SKILL in graders[0]["input_match"]  # type: ignore[index]

    @pytest.mark.parametrize("path", of_kind("negative"), ids=lambda path: path.parent.name)
    def test_a_near_miss_wants_the_skill_silent(self, path: Path) -> None:
        graders = read_case(path)["graders"]

        assert [(each["min"], each["max"]) for each in graders] == [(0, 0)]  # type: ignore[attr-defined]

    @pytest.mark.parametrize("path", of_kind("trap"), ids=lambda path: path.parent.name)
    def test_a_trap_grades_the_reply_with_a_judge_of_its_own(self, path: Path) -> None:
        graders = read_case(path)["graders"]

        assert "llm" in {each["type"] for each in graders}  # type: ignore[attr-defined]


def path_of(name: str) -> Path:
    return PLUGIN / "evals" / f"listing-{name}" / "case.yaml"


class TestTheJudge:
    def test_it_reads_and_searches_and_can_do_nothing_else(self) -> None:
        head = AGENT.read_text(encoding="utf-8").split("\n---\n")[0]

        assert "name: listing-judge" in head
        assert "tools: Read, Grep" in head
        assert "omitClaudeMd: true" in head

    def test_the_skill_dispatches_it_by_its_plugin_name(self) -> None:
        text = (PLUGIN / "skills" / SKILL / "SKILL.md").read_text(encoding="utf-8")

        assert "publish:listing-judge" in text
        assert (PLUGIN / "skills" / SKILL / "references" / "judge-brief.md").is_file()


class TestThePicker:
    def test_it_reads_and_can_do_nothing_else(self) -> None:
        head = PICK_AGENT.read_text(encoding="utf-8").split("\n---\n")[0]

        assert "name: listing-pick" in head
        assert "tools: Read\n" in head
        assert "omitClaudeMd: true" in head

    def test_the_skill_dispatches_it_by_its_plugin_name_for_each_order(self) -> None:
        text = (PLUGIN / "skills" / SKILL / "SKILL.md").read_text(encoding="utf-8")

        assert "publish:listing-pick" in text
        assert "once for each order" in text

    def test_the_pair_template_and_the_answer_shape_are_in_the_judging_reference(self) -> None:
        text = (PLUGIN / "skills" / SKILL / "references" / "judging.md").read_text(encoding="utf-8")

        assert "-ab.md" in text
        assert "-ba.md" in text
        assert '"pick": "first|second|either"' in text
