"""Trigger eval cases: every skill has its positives and near-misses, and each file is sound."""

from __future__ import annotations

import importlib
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
from conftest import PLUGIN_ROOT

EVALS = PLUGIN_ROOT / "evals"
SKILLS = PLUGIN_ROOT / "skills"
ENTRY = "resolve-entry"
POSITIVE = "positive"
NEGATIVE = "negative"
KINDS = (POSITIVE, NEGATIVE)
MIN_POSITIVES = 3
MIN_NEGATIVES = 2
# A skill fires in the first turns, so a longer run only adds cost.
TURNS = range(5, 9)
# Pilot runs took up to 163 s (long thinking at the entry gate); the harness default is 300 s.
MAX_TIMEOUT_SECONDS = 240

# A skill name or a plugin command in a prompt would tell the model which skill to pick.
PLUGIN_VOCABULARY = re.compile(r"\b(?:resolve-[a-z][\w-]*|dvr-[a-z][\w-]*|davinci-resolve)\b", re.I)
# A path is a slash that opens a word, `~/` or a drive letter; `and/or` and `24/7` are not paths.
PATH = re.compile(r"(?:^|[\s\"'(\[])/[\w.]|~/|\b[A-Za-z]:\\")
RESOLVE_WORD = re.compile(r"\b(?:resolve|davinci)\b", re.I)
# A near-miss that names the skill it belongs to also proves that skill took the prompt.
OWNER = re.compile(r"\bbelongs? to (resolve-[a-z][\w-]*)")
# The directory name is the one thing that can be read without parsing the file.
TRIGGER_DIRECTORY = re.compile(r"[a-z0-9-]+-(?:positive|negative)-\d+")

CASE_PATHS = sorted(EVALS.glob("*/case.yaml"))
TRIGGER_PATHS = [path for path in CASE_PATHS if TRIGGER_DIRECTORY.fullmatch(path.parent.name)]
ENTRY_STEM = ENTRY.removeprefix("resolve-")
ENTRY_NEGATIVE_PATHS = sorted(EVALS.glob(f"{ENTRY_STEM}-{NEGATIVE}-*/case.yaml"))


def case_id(path: Path) -> str:
    return path.parent.name


every_case = pytest.mark.parametrize("path", CASE_PATHS, ids=case_id)
every_trigger_case = pytest.mark.parametrize("path", TRIGGER_PATHS, ids=case_id)


def read_yaml(path: Path) -> object:
    # PyYAML ships no type stubs, so it is loaded by name; the dev group installs it.
    yaml = importlib.import_module("yaml")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def mapping(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def whole_number(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def texts(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


@dataclass(frozen=True)
class Case:
    path: Path
    data: dict[str, object]

    @property
    def execution(self) -> dict[str, object]:
        return mapping(self.data.get("execution"))

    @property
    def prompt(self) -> str:
        prompt = self.execution.get("prompt")
        return prompt if isinstance(prompt, str) else ""

    @property
    def allowed_tools(self) -> list[str]:
        return texts(self.execution.get("allowed_tools"))

    @property
    def description(self) -> str:
        description = self.data.get("description")
        return description if isinstance(description, str) else ""

    @property
    def max_turns(self) -> int:
        return whole_number(self.execution.get("max_turns"))

    @property
    def timeout_seconds(self) -> int:
        return whole_number(self.execution.get("timeout_seconds"))

    @property
    def tags(self) -> list[str]:
        return texts(self.data.get("tags"))

    @property
    def graders(self) -> list[dict[str, object]]:
        graders = self.data.get("graders")
        return [mapping(item) for item in graders] if isinstance(graders, list) else []

    @property
    def kind(self) -> str | None:
        return next((tag for tag in self.tags if tag in KINDS), None)

    @property
    def skill(self) -> str | None:
        return next((tag for tag in self.tags if tag not in KINDS), None)


@cache
def load_case(path: Path) -> Case:
    return Case(path, mapping(read_yaml(path)))


def trigger_cases() -> list[Case]:
    return [load_case(path) for path in TRIGGER_PATHS]


def skill_names() -> list[str]:
    return sorted(folder.name for folder in SKILLS.iterdir() if (folder / "SKILL.md").is_file())


def hidden_from_model(skill: str) -> bool:
    lines = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
    return "disable-model-invocation: true" in lines[1 : lines.index("---", 1)]


SKILL_NAMES = skill_names()
USER_ONLY_SKILLS = [skill for skill in SKILL_NAMES if hidden_from_model(skill)]
MODEL_SKILLS = [skill for skill in SKILL_NAMES if skill not in USER_ONLY_SKILLS]


def skill_call_pattern(skill: str) -> str:
    return r'"skill"\s*:\s*"(?:[\w-]+:)?' + skill + '"'


def expected_grader(skill: str, kind: str) -> dict[str, object]:
    check: dict[str, object] = {
        "type": "tool_used",
        "tool": "Skill",
        "input_match": skill_call_pattern(skill),
    }
    if kind == POSITIVE:
        return {"name": "skill-fired", **check}
    # `max: 0` alone never passes since `min` stays 1; `arm: both` scores it without the plugin too.
    return {"name": "skill-silent", **check, "min": 0, "max": 0, "arm": "both"}


def owner_of(case: Case) -> str | None:
    found = OWNER.search(case.description) if case.kind == NEGATIVE else None
    return found.group(1) if found else None


def expected_graders(case: Case) -> list[dict[str, object]]:
    graders = [expected_grader(case.skill or "", case.kind or "")]
    owner = owner_of(case)
    return (
        graders
        if owner is None
        else [*graders, {**expected_grader(owner, POSITIVE), "name": "owner-fired"}]
    )


OWNED_NEGATIVE_PATHS = [path for path in TRIGGER_PATHS if owner_of(load_case(path))]


class TestCaseFile:
    @every_case
    def test_the_name_is_the_directory_name(self, path: Path) -> None:
        assert load_case(path).data.get("name") == path.parent.name

    @every_case
    def test_the_keys_every_case_needs_are_present(self, path: Path) -> None:
        assert {"schema_version", "name", "execution", "graders"} <= set(load_case(path).data)

    @every_case
    def test_the_prompt_is_text(self, path: Path) -> None:
        assert load_case(path).prompt.strip() != ""

    @every_case
    def test_a_case_has_a_grader(self, path: Path) -> None:
        assert load_case(path).graders != []


class TestPrompts:
    @every_case
    def test_a_prompt_names_no_skill_and_no_tool_of_the_plugin(self, path: Path) -> None:
        assert PLUGIN_VOCABULARY.findall(load_case(path).prompt) == []

    @every_case
    def test_a_prompt_holds_no_path(self, path: Path) -> None:
        assert PATH.findall(load_case(path).prompt) == []

    def test_no_two_cases_share_a_prompt(self) -> None:
        prompts = Counter(" ".join(load_case(p).prompt.split()).casefold() for p in CASE_PATHS)

        assert [prompt for prompt, count in prompts.items() if count > 1] == []

    @pytest.mark.parametrize(
        "prompt",
        [
            "use resolve-timeline for this",
            "run /resolve-init now",
            "Resolve-Render please",
            "ask davinci-resolve to render",
            "call dvr-doctor first",
        ],
    )
    def test_the_vocabulary_check_catches_a_name(self, prompt: str) -> None:
        assert PLUGIN_VOCABULARY.search(prompt)

    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_the_vocabulary_check_catches_every_skill_of_the_plugin(self, skill: str) -> None:
        assert PLUGIN_VOCABULARY.search(f"please use {skill} here")

    @pytest.mark.parametrize(
        "prompt",
        [
            "Open my DaVinci Resolve Studio project",
            "I cannot resolve this error",
            "my resolve timeline is slow",
            "the plugin for DaVinci Resolve 21",
        ],
    )
    def test_the_vocabulary_check_lets_plain_wording_through(self, prompt: str) -> None:
        assert PLUGIN_VOCABULARY.search(prompt) is None

    @pytest.mark.parametrize(
        "prompt",
        [
            "/home/me/clip.mp4 is broken",
            "import the files from (/mnt/media) please",
            'the folder "/tmp/take" is empty',
            "copy it to ~/Videos",
            r"C:\Users\me\clip.mov",
        ],
    )
    def test_the_path_check_catches_a_path(self, prompt: str) -> None:
        assert PATH.search(prompt)

    @pytest.mark.parametrize(
        "prompt",
        [
            "use a 50 / 50 split and/or a 24/7 render",
            "crop it from 16:9/9:16",
            "see https://example.com/page for the codec list",
            "the clip is w/o sound",
            "a tilde ~ alone is fine",
        ],
    )
    def test_the_path_check_lets_ordinary_slashes_through(self, prompt: str) -> None:
        assert PATH.search(prompt) is None


class TestTriggerCases:
    @every_trigger_case
    def test_the_tags_are_the_skill_then_the_kind(self, path: Path) -> None:
        case = load_case(path)

        assert case.tags == [case.skill, case.kind]

    @every_trigger_case
    def test_the_tagged_skill_exists(self, path: Path) -> None:
        assert load_case(path).skill in SKILL_NAMES

    @every_trigger_case
    def test_the_name_says_the_skill_the_kind_and_a_number(self, path: Path) -> None:
        case = load_case(path)
        stem = (case.skill or "").removeprefix("resolve-")

        assert re.fullmatch(rf"{stem}-{case.kind}-\d+", path.parent.name)

    @every_trigger_case
    def test_the_description_says_what_the_case_probes(self, path: Path) -> None:
        assert load_case(path).description.strip() != ""

    @every_trigger_case
    def test_the_turn_cap_is_small(self, path: Path) -> None:
        assert load_case(path).max_turns in TURNS

    @every_trigger_case
    def test_the_time_limit_is_small(self, path: Path) -> None:
        assert 0 < load_case(path).timeout_seconds <= MAX_TIMEOUT_SECONDS

    @every_trigger_case
    def test_the_run_may_call_the_skill_tool(self, path: Path) -> None:
        assert "Skill" in load_case(path).allowed_tools

    @every_trigger_case
    def test_the_graders_are_the_skill_check_then_the_owner_check(self, path: Path) -> None:
        case = load_case(path)
        expected = expected_graders(case)

        assert case.graders in (expected, expected[:1])

    @pytest.mark.parametrize("path", OWNED_NEGATIVE_PATHS, ids=case_id)
    def test_a_near_miss_that_names_its_owner_checks_that_the_owner_fired(self, path: Path) -> None:
        case = load_case(path)

        assert case.graders == expected_graders(case)

    @pytest.mark.parametrize("path", OWNED_NEGATIVE_PATHS, ids=case_id)
    def test_a_named_owner_is_another_skill_the_model_may_start(self, path: Path) -> None:
        case = load_case(path)

        assert owner_of(case) in [skill for skill in MODEL_SKILLS if skill != case.skill]

    @pytest.mark.parametrize("path", ENTRY_NEGATIVE_PATHS, ids=case_id)
    def test_a_negative_of_the_entry_skill_does_not_mention_resolve(self, path: Path) -> None:
        assert RESOLVE_WORD.search(load_case(path).prompt) is None


class TestOwner:
    @pytest.mark.parametrize(
        ("description", "owner"),
        [
            ("Near-miss: proof of the file belongs to resolve-verify.", "resolve-verify"),
            ("Near-miss: tracks belong to resolve-timeline.", "resolve-timeline"),
            ("Near-miss: a freeze, but outside Resolve.", None),
            ("Near-miss: the removal belongs to the user.", None),
        ],
        ids=["belongs", "belong", "no-owner", "not-a-skill"],
    )
    def test_the_owner_is_read_from_a_near_miss_description(
        self, description: str, owner: str | None
    ) -> None:
        case = Case(
            Path("case.yaml"), {"description": description, "tags": ["resolve-render", NEGATIVE]}
        )

        assert owner_of(case) == owner

    def test_a_positive_case_has_no_owner(self) -> None:
        description = "Literal render trigger; proof of the file belongs to resolve-verify."
        case = Case(
            Path("case.yaml"), {"description": description, "tags": ["resolve-render", POSITIVE]}
        )

        assert owner_of(case) is None


class TestSkillCallPattern:
    @pytest.mark.parametrize(
        "tool_input",
        [
            '{"skill":"resolve-render"}',
            '{"skill": "resolve-render", "args": "ProRes"}',
            '{"skill" : "davinci-resolve:resolve-render"}',
            '{"args":"x","skill":"davinci-resolve:resolve-render"}',
        ],
    )
    def test_a_call_of_the_skill_matches(self, tool_input: str) -> None:
        assert re.search(skill_call_pattern("resolve-render"), tool_input)

    @pytest.mark.parametrize(
        "tool_input",
        [
            '{"skill":"resolve-render-extra"}',
            '{"skill":"my-resolve-render"}',
            '{"skill":"resolve-verify"}',
            '{"skill":"davinci-resolve:resolve-verify"}',
            '{"command":"resolve-render"}',
            '{"skill":"render"}',
        ],
    )
    def test_a_call_of_anything_else_does_not(self, tool_input: str) -> None:
        assert re.search(skill_call_pattern("resolve-render"), tool_input) is None


class TestCoverage:
    @staticmethod
    def count(skill: str, kind: str) -> int:
        return sum(1 for case in trigger_cases() if (case.skill, case.kind) == (skill, kind))

    @pytest.mark.parametrize("skill", MODEL_SKILLS)
    def test_a_skill_the_model_may_start_has_enough_positive_cases(self, skill: str) -> None:
        assert self.count(skill, POSITIVE) >= MIN_POSITIVES

    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_every_skill_has_enough_near_miss_cases(self, skill: str) -> None:
        assert self.count(skill, NEGATIVE) >= MIN_NEGATIVES

    @pytest.mark.parametrize("skill", USER_ONLY_SKILLS)
    def test_a_skill_only_the_user_starts_has_no_positive_case(self, skill: str) -> None:
        assert self.count(skill, POSITIVE) == 0
