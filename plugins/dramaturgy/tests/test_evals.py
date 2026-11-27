"""Trigger eval cases: every skill has its positives and near-misses, and each file is sound."""

from __future__ import annotations

import importlib
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
EVALS = PLUGIN / "evals"
SKILLS = PLUGIN / "skills"
PREFIX = "drama-"
POSITIVE = "positive"
NEGATIVE = "negative"
KINDS = (POSITIVE, NEGATIVE)
MIN_POSITIVES = 3
MIN_NEGATIVES = 2
# The price of a full run is worked out for three runs a case, and a pass needs all three.
RUNS = 3
# A skill fires in the first turns, so a longer run only adds cost.
TURNS = range(5, 9)
MAX_TIMEOUT_SECONDS = 240
# A prompt reads like a message to a colleague: not a keyword and not a brief.
PROMPT_WORDS = range(8, 71)

# A skill name or a plugin command in a prompt would tell the model which skill to pick.
PLUGIN_VOCABULARY = re.compile(r"\b(?:drama-[a-z][\w-]*|dramakit|dramaturgy)\b", re.I)
# A path is a slash that opens a word, `~/` or a drive letter; `and/or` and `24/7` are not paths.
PATH = re.compile(r"(?:^|[\s\"'(\[])/[\w.]|~/|\b[A-Za-z]:\\")
# The case runs with the Skill tool alone, so a request to open, run or save something leaves the
# model flailing until the turn cap (14 turns in one davinci-resolve run).
NEEDS_TOOLS = re.compile(
    r"\b(?:files?|folders?|directory|directories|terminal|commands?|shell|bash|execute|"
    r"install|download|upload)\b",
    re.I,
)
# A near-miss names the skill it belongs to; that skill firing proves the prompt was taken.
OWNER = re.compile(r"\bbelongs? to (drama-[a-z][\w-]*)")
# The quoted trigger phrases of a skill description: 'plan the shots', 'fix a shot'.
QUOTED_PHRASE = re.compile(r"(?<!\w)'([^']+)'(?!\w)")
# The directory name is the one thing that can be read without parsing the file.
TRIGGER_DIRECTORY = re.compile(r"[a-z0-9-]+-(?:positive|negative)-\d+")

# A behaviour case seeds a situation in its prompt and grades the reply, not the skill call.
BEHAVIOUR_DIRECTORY = re.compile(r"[a-z0-9-]+-trap-\d+")
BEHAVIOUR_TAG = "behaviour"
BEHAVIOUR_PROMPT_WORDS = range(30, 201)

CASE_PATHS = sorted(EVALS.glob("*/case.yaml"))
TRIGGER_PATHS = [path for path in CASE_PATHS if TRIGGER_DIRECTORY.fullmatch(path.parent.name)]
BEHAVIOUR_PATHS = [path for path in CASE_PATHS if BEHAVIOUR_DIRECTORY.fullmatch(path.parent.name)]


def case_id(path: Path) -> str:
    return path.parent.name


every_case = pytest.mark.parametrize("path", CASE_PATHS, ids=case_id)
every_trigger_case = pytest.mark.parametrize("path", TRIGGER_PATHS, ids=case_id)
every_behaviour_case = pytest.mark.parametrize("path", BEHAVIOUR_PATHS, ids=case_id)


def read_yaml(path: Path) -> object:
    # PyYAML has no stubs in this repository and the plugin never imports it at run time.
    yaml = importlib.import_module("yaml")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def mapping(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def whole_number(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def texts(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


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
    def runs(self) -> int:
        return whole_number(self.data.get("runs"))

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


def frontmatter_lines(skill: str) -> list[str]:
    lines = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
    return lines[1 : lines.index("---", 1)]


def skill_names() -> list[str]:
    return sorted(folder.name for folder in SKILLS.iterdir() if (folder / "SKILL.md").is_file())


def hidden_from_model(skill: str) -> bool:
    return "disable-model-invocation: true" in frontmatter_lines(skill)


def description_of(skill: str) -> str:
    line = next(line for line in frontmatter_lines(skill) if line.startswith("description:"))
    return line.partition(":")[2].strip()


def quoted_phrases(description: str) -> list[str]:
    return [normalized(phrase) for phrase in QUOTED_PHRASE.findall(description)]


SKILL_NAMES = skill_names()
TRIGGER_PHRASES = [
    phrase for skill in SKILL_NAMES for phrase in quoted_phrases(description_of(skill))
]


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
    if owner is None:
        return graders
    return [*graders, {**expected_grader(owner, POSITIVE), "name": "owner-fired"}]


POSITIVE_PATHS = [path for path in TRIGGER_PATHS if load_case(path).kind == POSITIVE]
NEGATIVE_PATHS = [path for path in TRIGGER_PATHS if load_case(path).kind == NEGATIVE]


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

    def test_the_suite_has_cases(self) -> None:
        assert CASE_PATHS

    def test_every_case_directory_is_named_as_a_trigger_or_a_behaviour_case(self) -> None:
        assert sorted([*TRIGGER_PATHS, *BEHAVIOUR_PATHS]) == CASE_PATHS


class TestBehaviourCases:
    @every_behaviour_case
    def test_the_tags_are_the_skill_then_the_behaviour_tag(self, path: Path) -> None:
        case = load_case(path)

        assert case.tags == [case.skill, BEHAVIOUR_TAG]
        assert case.skill in SKILL_NAMES

    @every_behaviour_case
    def test_the_name_says_the_skill_and_a_number(self, path: Path) -> None:
        stem = (load_case(path).skill or "").removeprefix(PREFIX)

        assert re.fullmatch(rf"{stem}-trap-\d+", path.parent.name)

    @every_behaviour_case
    def test_the_skill_check_comes_first_and_the_reply_is_graded_too(self, path: Path) -> None:
        graders = load_case(path).graders
        skill = load_case(path).skill or ""

        assert graders[0] == {**expected_grader(skill, POSITIVE)}
        assert {"regex", "llm"} <= {grader.get("type") for grader in graders[1:]}

    @every_behaviour_case
    def test_the_run_is_short_and_may_call_the_skill_tool_and_nothing_else(
        self, path: Path
    ) -> None:
        case = load_case(path)

        assert case.allowed_tools == ["Skill"]
        assert case.max_turns in TURNS
        assert 0 < case.timeout_seconds <= MAX_TIMEOUT_SECONDS

    @every_behaviour_case
    def test_a_regex_grader_names_its_target(self, path: Path) -> None:
        regexes = [g for g in load_case(path).graders if g.get("type") == "regex"]

        assert [each.get("target") for each in regexes] == ["last_message"] * len(regexes)
        assert [re.compile(str(each["pattern"])) for each in regexes]

    def test_every_skill_with_behaviour_cases_has_at_least_two(self) -> None:
        counts = Counter(load_case(path).skill for path in BEHAVIOUR_PATHS)

        assert [skill for skill, count in counts.items() if count < 2] == []


class TestPrompts:
    @every_case
    def test_a_prompt_names_no_skill_and_no_tool_of_the_plugin(self, path: Path) -> None:
        assert PLUGIN_VOCABULARY.findall(load_case(path).prompt) == []

    @every_trigger_case
    def test_a_prompt_holds_no_path(self, path: Path) -> None:
        assert PATH.findall(load_case(path).prompt) == []

    @every_trigger_case
    def test_a_prompt_asks_for_no_file_folder_or_command(self, path: Path) -> None:
        assert NEEDS_TOOLS.findall(load_case(path).prompt) == []

    @every_case
    def test_a_prompt_copies_no_trigger_phrase_of_any_skill(self, path: Path) -> None:
        prompt = normalized(load_case(path).prompt)

        assert [phrase for phrase in TRIGGER_PHRASES if phrase in prompt] == []

    @every_trigger_case
    def test_a_prompt_has_the_length_of_a_message(self, path: Path) -> None:
        assert len(load_case(path).prompt.split()) in PROMPT_WORDS

    @every_behaviour_case
    def test_a_behaviour_prompt_holds_its_situation_and_no_path(self, path: Path) -> None:
        prompt = load_case(path).prompt

        assert len(prompt.split()) in BEHAVIOUR_PROMPT_WORDS
        assert PATH.findall(prompt) == []

    def test_no_two_cases_share_a_prompt(self) -> None:
        prompts = Counter(" ".join(load_case(p).prompt.split()).casefold() for p in CASE_PATHS)

        assert [prompt for prompt, count in prompts.items() if count > 1] == []

    @pytest.mark.parametrize(
        "prompt",
        [
            "use drama-shots for this",
            "run /drama-audio now",
            "Drama-Review please",
            "ask dramakit to check it",
            "send it through dramaturgy",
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
            "I want to make a drama about two sisters",
            "the drama of the last scene",
            "a dramatic turn in act two",
            "an ordinary sentence",
        ],
    )
    def test_the_vocabulary_check_lets_plain_wording_through(self, prompt: str) -> None:
        assert PLUGIN_VOCABULARY.search(prompt) is None

    @pytest.mark.parametrize(
        "prompt",
        [
            "/home/me/clip.mp4 is broken",
            "take the clips from (/mnt/media) please",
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
            "use a 50 / 50 split and/or a 24/7 cut",
            "crop it from 16:9/9:16",
            "see https://example.com/page for the idea",
            "the clip is w/o sound",
            "a tilde ~ alone is fine",
        ],
    )
    def test_the_path_check_lets_ordinary_slashes_through(self, prompt: str) -> None:
        assert PATH.search(prompt) is None

    @pytest.mark.parametrize(
        "prompt",
        [
            "open the file with my notes",
            "read the folder of clips",
            "Run the command first",
            "use the terminal",
            "save my script to disk and upload it",
            "FILES are listed",
        ],
    )
    def test_the_tool_check_catches_a_request_the_run_cannot_serve(self, prompt: str) -> None:
        assert NEEDS_TOOLS.search(prompt)

    @pytest.mark.parametrize(
        "prompt",
        [
            "my profile picture is a still from the film",
            "the commander says nothing",
            "a shellfish stall at the market",
            "forty clips from a trip",
        ],
    )
    def test_the_tool_check_ignores_words_that_only_contain_one(self, prompt: str) -> None:
        assert NEEDS_TOOLS.search(prompt) is None


class TestTriggerPhrases:
    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_every_description_quotes_its_phrases(self, skill: str) -> None:
        assert len(quoted_phrases(description_of(skill))) >= 3

    @pytest.mark.parametrize(
        ("description", "phrases"),
        [
            ("as in 'plan the shots' or 'Fix a  Shot'.", ["plan the shots", "fix a shot"]),
            ("the user's job and the model's work", []),
            ("no quotes at all", []),
        ],
        ids=["two", "apostrophes-in-words", "none"],
    )
    def test_phrases_are_read_from_single_quotes(
        self, description: str, phrases: list[str]
    ) -> None:
        assert quoted_phrases(description) == phrases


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
        stem = (case.skill or "").removeprefix(PREFIX)

        assert re.fullmatch(rf"{stem}-{case.kind}-\d+", path.parent.name)

    @every_trigger_case
    def test_the_description_says_what_the_case_probes(self, path: Path) -> None:
        assert load_case(path).description.strip() != ""

    @every_trigger_case
    def test_every_case_asks_for_the_runs_the_price_assumes(self, path: Path) -> None:
        assert load_case(path).runs == RUNS

    @every_trigger_case
    def test_the_turn_cap_is_small(self, path: Path) -> None:
        assert load_case(path).max_turns in TURNS

    @every_trigger_case
    def test_the_time_limit_is_small(self, path: Path) -> None:
        assert 0 < load_case(path).timeout_seconds <= MAX_TIMEOUT_SECONDS

    @every_trigger_case
    def test_the_run_may_call_the_skill_tool_and_nothing_else(self, path: Path) -> None:
        assert load_case(path).allowed_tools == ["Skill"]

    @every_trigger_case
    def test_the_graders_are_the_skill_check_then_the_owner_check(self, path: Path) -> None:
        case = load_case(path)

        assert case.graders == expected_graders(case)

    @pytest.mark.parametrize("path", NEGATIVE_PATHS, ids=case_id)
    def test_a_near_miss_names_the_skill_it_belongs_to(self, path: Path) -> None:
        assert owner_of(load_case(path)) is not None

    @pytest.mark.parametrize("path", NEGATIVE_PATHS, ids=case_id)
    def test_a_named_owner_is_another_skill_of_the_plugin(self, path: Path) -> None:
        case = load_case(path)
        others = [skill for skill in SKILL_NAMES if skill != case.skill]

        assert owner_of(case) in others

    @pytest.mark.parametrize("path", POSITIVE_PATHS, ids=case_id)
    def test_a_positive_case_names_no_owner(self, path: Path) -> None:
        assert OWNER.search(load_case(path).description) is None


class TestOwner:
    @pytest.mark.parametrize(
        ("description", "owner"),
        [
            ("Near-miss: the beats belong to drama-story.", "drama-story"),
            ("Near-miss: a critique belongs to drama-review.", "drama-review"),
            ("Near-miss: a freeze, but outside the plugin.", None),
            ("Near-miss: the removal belongs to the user.", None),
        ],
        ids=["belong", "belongs", "no-owner", "not-a-skill"],
    )
    def test_the_owner_is_read_from_a_near_miss_description(
        self, description: str, owner: str | None
    ) -> None:
        case = Case(
            Path("case.yaml"), {"description": description, "tags": ["drama-bible", NEGATIVE]}
        )

        assert owner_of(case) == owner

    def test_a_positive_case_has_no_owner(self) -> None:
        description = "Literal trigger; the critique belongs to drama-review."
        case = Case(
            Path("case.yaml"), {"description": description, "tags": ["drama-bible", POSITIVE]}
        )

        assert owner_of(case) is None


class TestSkillCallPattern:
    @pytest.mark.parametrize(
        "tool_input",
        [
            '{"skill":"drama-shots"}',
            '{"skill": "drama-shots", "args": "act 2"}',
            '{"skill" : "dramaturgy:drama-shots"}',
            '{"args":"x","skill":"dramaturgy:drama-shots"}',
        ],
    )
    def test_a_call_of_the_skill_matches(self, tool_input: str) -> None:
        assert re.search(skill_call_pattern("drama-shots"), tool_input)

    @pytest.mark.parametrize(
        "tool_input",
        [
            '{"skill":"drama-shots-extra"}',
            '{"skill":"my-drama-shots"}',
            '{"skill":"drama-story"}',
            '{"skill":"dramaturgy:drama-story"}',
            '{"command":"drama-shots"}',
            '{"skill":"shots"}',
        ],
    )
    def test_a_call_of_anything_else_does_not(self, tool_input: str) -> None:
        assert re.search(skill_call_pattern("drama-shots"), tool_input) is None


class TestCoverage:
    @staticmethod
    def count(skill: str, kind: str) -> int:
        return sum(1 for case in trigger_cases() if (case.skill, case.kind) == (skill, kind))

    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_every_skill_has_enough_positive_cases(self, skill: str) -> None:
        assert self.count(skill, POSITIVE) >= MIN_POSITIVES

    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_every_skill_has_enough_near_miss_cases(self, skill: str) -> None:
        assert self.count(skill, NEGATIVE) >= MIN_NEGATIVES

    @pytest.mark.parametrize("skill", SKILL_NAMES)
    def test_no_skill_is_hidden_from_the_model(self, skill: str) -> None:
        # A skill only the user may start could not fire, so its positive cases would be wrong.
        assert not hidden_from_model(skill)
