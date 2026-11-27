"""SHT-083: the rule that has a reviewer find a move into, onto, out of or off something that no
position records, and the text that has the writer record it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from dramakit.cli import EXIT_OK
from dramakit.evidence import EvidenceKind
from dramakit.rules import REVIEWER, Mode, Override, Rule, RuleQuery, RuleRegistry, Tier
from fixtures_package import WritePackage
from skill_docs import SKILLS_DIR
from stage_docs import run_command

RULE = "SHT-083"
SHOTS = SKILLS_DIR / "drama-shots"
REVIEW = SKILLS_DIR / "drama-review"
JUDGEMENT = SHOTS / "references" / "judgement.md"

RULE_ID = re.compile(r"(?<![\w-])[A-Z]{3}-\d{3}(?![\w-])")
BRIEF_COMMAND = re.compile(r"^dramakit review rules (\S+) ", re.MULTILINE)
RULE_LIST = re.compile(r"judged by reading: (.+?)\. All of them")
BRIEF_LINE = re.compile(rf"^- {RULE}: (.+)$", re.MULTILINE)
TABLE_ROW = re.compile(rf"^\| {RULE} ", re.MULTILINE)
MOVES = ("into", "onto", "out of", "off")

JudgedBy = Callable[..., dict[str, list[str]]]


@pytest.fixture(scope="module")
def rule(shipped_registry: RuleRegistry) -> Rule:
    return shipped_registry.get(RULE)


@pytest.fixture
def judged_by(write_package: WritePackage) -> JudgedBy:
    def plan(edits: Mapping[str, object], *, base: str = "harbour") -> dict[str, list[str]]:
        package = write_package(edits, base=base)
        status, out, err = run_command(
            "review", "plan", str(package), "--skill", "drama-shots", "--json"
        )
        assert (status, err) == (EXIT_OK, "")
        return {each["name"]: each["rules"] for each in json.loads(out)["passes"]}

    return plan


def judged_by_shots_skill(registry: RuleRegistry) -> list[str]:
    selected = registry.select(RuleQuery(skill="drama-shots"))
    return sorted(each.id for each in selected if each.check == REVIEWER)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestTheRule:
    def test_a_reviewer_judges_it_in_the_pass_that_reads_what_holds_across_cuts(
        self, rule: Rule
    ) -> None:
        assert (rule.check, rule.evaluator, rule.skill) == (REVIEWER, "continuity", "drama-shots")

    def test_it_is_a_craft_default_the_user_may_keep_with_a_reason(self, rule: Rule) -> None:
        assert (rule.tier, rule.override) == (Tier.CRAFT, Override.WITH_REASON)

    def test_it_binds_generated_and_mixed_shots_only(self, rule: Rule) -> None:
        assert (rule.modes, rule.applies_to) == ((Mode.GENERATED, Mode.MIXED), ())

    def test_the_statement_names_the_four_moves(self, rule: Rule) -> None:
        assert [word for word in MOVES if word in rule.statement] == list(MOVES)

    def test_the_choice_of_a_judge_is_recorded_as_untested(self, rule: Rule) -> None:
        kinds = [(each.kind, each.verified_on is None) for each in rule.evidence]

        assert kinds == [(EvidenceKind.DEFINITION, False), (EvidenceKind.THEORY, True)]
        assert "UNTESTED" in (rule.evidence[-1].note or "")


class TestWhereItIsJudged:
    def test_a_generated_piece_has_it_judged_once(self, judged_by: JudgedBy) -> None:
        passes = judged_by({})

        assert len([name for name, rules in passes.items() if RULE in rules]) == 1

    def test_a_footage_piece_is_not_asked_for_it(self, judged_by: JudgedBy) -> None:
        passes = judged_by({}, base="kitchen")

        assert [name for name, rules in passes.items() if RULE in rules] == []


class TestTheSkillsTeachIt:
    def test_the_judge_brief_is_given_every_rule_the_skill_judges(
        self, shipped_registry: RuleRegistry
    ) -> None:
        (ids,) = BRIEF_COMMAND.findall(read(JUDGEMENT))

        assert ids.split(",") == judged_by_shots_skill(shipped_registry)

    def test_the_list_of_the_judged_rules_names_the_same_ones(
        self, shipped_registry: RuleRegistry
    ) -> None:
        (listed,) = RULE_LIST.findall(read(JUDGEMENT))

        assert RULE_ID.findall(listed) == judged_by_shots_skill(shipped_registry)

    def test_the_table_has_a_row_for_it(self) -> None:
        assert len(TABLE_ROW.findall(read(JUDGEMENT))) == 1

    def test_the_brief_puts_the_question_of_the_move_to_the_judge(self) -> None:
        (line,) = BRIEF_LINE.findall(read(JUDGEMENT))

        assert [word for word in (*MOVES, "positions") if word in line] == [*MOVES, "positions"]

    def test_the_continuity_pass_names_it(self) -> None:
        text = read(REVIEW / "references" / "evaluators.md")
        (line,) = [each for each in text.splitlines() if each.startswith("- `continuity`")]

        assert RULE in line

    def test_the_writer_is_told_to_record_the_move(self) -> None:
        text = read(SHOTS / "SKILL.md")
        (step,) = [each for each in text.splitlines() if "**Write the shot fields.**" in each]

        assert [word for word in ("`positions`", RULE) if word in step] == ["`positions`", RULE]

    def test_the_field_reference_says_when_a_position_is_written(self) -> None:
        text = read(SHOTS / "references" / "fields-and-export.md")
        (row,) = [each for each in text.splitlines() if each.startswith("| `positions`")]

        assert RULE in row
