"""SHT-050: the rule that has a reviewer judge the physics of an action inside one clip."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping

import pytest
from dramakit.cli import EXIT_OK
from dramakit.evidence import EvidenceKind
from dramakit.findings import Severity
from dramakit.rules import REVIEWER, Mode, Override, Rule, RuleQuery, RuleRegistry, Tier
from fixtures_package import WritePackage
from skill_docs import SKILLS_DIR
from stage_docs import run_command

RULE = "SHT-050"
SHOTS = SKILLS_DIR / "drama-shots"
JUDGEMENT = SHOTS / "references" / "judgement.md"
PHYSICS = SHOTS / "references" / "physics-in-a-clip.md"

RULE_ID = re.compile(r"(?<![\w-])[A-Z]{3}-\d{3}(?![\w-])")
BRIEF_COMMAND = re.compile(r"^dramakit review rules (\S+) ", re.MULTILINE)
RULE_LIST = re.compile(r"judged by reading: (.+?)\. All of them")
BRIEF_LINE = re.compile(rf"^- {RULE}: (.+)$", re.MULTILINE)
BRIEF_QUESTION = re.compile(r"(?:: |; )([1-8]) (?:does|is) ")
TABLE_QUESTION = re.compile(r"^\| ([1-8]) +\|", re.MULTILINE)

JudgedBy = Callable[..., dict[str, list[str]]]


@pytest.fixture(scope="module")
def rule(shipped_registry: RuleRegistry) -> Rule:
    return shipped_registry.get(RULE)


@pytest.fixture
def judged_by(write_package: WritePackage) -> JudgedBy:
    """Runs `dramakit review plan --skill drama-shots` on an example edited as `write_package`
    takes it; gives the rules of each pass by the name of the pass.
    """

    def plan(edits: Mapping[str, object], *, base: str = "harbour") -> dict[str, list[str]]:
        package = write_package(edits, base=base)
        status, out, err = run_command(
            "review", "plan", str(package), "--skill", "drama-shots", "--json"
        )
        assert (status, err) == (EXIT_OK, "")
        return {each["name"]: each["rules"] for each in json.loads(out)["passes"]}

    return plan


def passes_with(passes: Mapping[str, list[str]]) -> list[str]:
    return [name for name, rules in passes.items() if RULE in rules]


def judged_by_shots_skill(registry: RuleRegistry) -> list[str]:
    selected = registry.select(RuleQuery(skill="drama-shots"))
    return sorted(each.id for each in selected if each.check == REVIEWER)


class TestTheRule:
    def test_a_reviewer_judges_it_in_the_pass_that_reads_what_the_model_is_asked(
        self, rule: Rule
    ) -> None:
        assert (rule.check, rule.evaluator, rule.skill) == (
            REVIEWER,
            "generator-linter",
            "drama-shots",
        )

    def test_a_finding_is_an_info_at_most(self, rule: Rule) -> None:
        assert (rule.tier, rule.tier.ceiling) == (Tier.TASTE, Severity.INFO)

    def test_the_user_may_keep_a_flagged_shot_with_a_reason(self, rule: Rule) -> None:
        assert rule.override is Override.WITH_REASON

    def test_it_binds_generated_and_mixed_shots_only(self, rule: Rule) -> None:
        assert rule.modes == (Mode.GENERATED, Mode.MIXED)

    def test_it_holds_for_every_family(self, rule: Rule) -> None:
        assert rule.applies_to == ()

    def test_no_run_of_a_model_stands_behind_it(self, rule: Rule) -> None:
        assert [(each.kind, each.verified_on is None) for each in rule.evidence] == [
            (EvidenceKind.DEFINITION, False),
            (EvidenceKind.COMMUNITY, False),
            (EvidenceKind.THEORY, True),
        ]


class TestWhereItIsJudged:
    @pytest.mark.parametrize(
        ("seconds", "name"),
        [
            pytest.param(30, "general", id="30 s"),
            pytest.param(60, "general", id="60 s"),
            pytest.param(120, "general", id="120 s"),
            pytest.param(300, "generator-linter", id="300 s"),
        ],
    )
    def test_it_goes_to_the_generator_pass_when_the_runtime_has_one_and_to_the_general_pass_if_not(
        self, judged_by: JudgedBy, seconds: int, name: str
    ) -> None:
        passes = judged_by({"brief.runtime_s": seconds})

        assert passes_with(passes) == [name]

    def test_a_mixed_piece_of_generated_shots_has_it_too(self, judged_by: JudgedBy) -> None:
        passes = judged_by({"brief.runtime_s": 300, "brief.mode": "mixed"})

        assert passes_with(passes) == ["generator-linter"]

    @pytest.mark.parametrize("seconds", [30, 300])
    def test_a_footage_piece_is_not_asked_for_it(self, judged_by: JudgedBy, seconds: int) -> None:
        passes = judged_by({"brief.runtime_s": seconds}, base="kitchen")

        assert passes_with(passes) == []


class TestTheSkillTeachesIt:
    def test_the_judge_brief_is_given_every_rule_the_skill_judges(
        self, shipped_registry: RuleRegistry
    ) -> None:
        (ids,) = BRIEF_COMMAND.findall(JUDGEMENT.read_text(encoding="utf-8"))

        assert ids.split(",") == judged_by_shots_skill(shipped_registry)

    def test_the_list_of_the_judged_rules_names_the_same_ones(
        self, shipped_registry: RuleRegistry
    ) -> None:
        (listed,) = RULE_LIST.findall(JUDGEMENT.read_text(encoding="utf-8"))

        assert RULE_ID.findall(listed) == judged_by_shots_skill(shipped_registry)

    def test_the_brief_puts_the_eight_questions_to_the_judge_in_order(self) -> None:
        (line,) = BRIEF_LINE.findall(JUDGEMENT.read_text(encoding="utf-8"))

        assert BRIEF_QUESTION.findall(line) == list("12345678")

    def test_the_reference_holds_the_same_eight(self) -> None:
        numbers = TABLE_QUESTION.findall(PHYSICS.read_text(encoding="utf-8"))

        assert numbers == list("12345678")
