"""The depth table of the review skill against the plan that `dramakit review plan` prints."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from itertools import pairwise

import pytest
from dramakit.cli import EXIT_OK
from dramakit.families import Families
from dramakit.review_data import ReviewData
from dramakit.rules import REVIEWER, Mode, RuleRegistry
from fixtures_families import shipped_families as shipped_families  # the fixture
from fixtures_package import WritePackage
from fixtures_review import shipped_review as shipped_review  # the fixture
from review_depth_docs import (
    EVALUATORS,
    HEADING,
    NO_AUDITION,
    Plan,
    Row,
    depth_rows,
    read_plan,
)
from stage_docs import run_command

ReviewPlanOf = Callable[..., Plan]

CLASSES = [30, 60, 120, 300]

# The mode of the brief with the example whose package it is put on.
MODES = [
    pytest.param("generated", "harbour", id="generated"),
    pytest.param("mixed", "harbour", id="mixed on the generated example"),
    pytest.param("mixed", "kitchen", id="mixed on the footage example"),
    pytest.param("footage", "kitchen", id="footage"),
]

EDGES = [
    (0.5, 30),
    (30, 30),
    (30.5, 60),
    (60, 60),
    (61, 120),
    (120, 120),
    (121, 300),
    (300, 300),
    (301, 300),
    (3600, 300),
]


@pytest.fixture(scope="module")
def table() -> Mapping[int, Row]:
    """The depth table as the skill text has it now, by the seconds of the class."""
    return {row.seconds: row for row in depth_rows(EVALUATORS.read_text(encoding="utf-8"))}


@pytest.fixture
def review_plan_of(write_package: WritePackage) -> ReviewPlanOf:
    """Runs `dramakit review plan` on an example edited as `write_package` takes it; reads it."""

    def plan(
        edits: Mapping[str, object], *, base: str = "harbour", skill: str | None = None
    ) -> Plan:
        package = write_package(edits, base=base)
        scope = ["--skill", skill] if skill else []
        status, out, err = run_command("review", "plan", str(package), *scope)
        assert (status, err) == (EXIT_OK, "")
        return read_plan(out)

    return plan


def piece(seconds: float, mode: str = "generated") -> dict[str, object]:
    return {"brief.runtime_s": seconds, "brief.mode": mode}


class TestTheTable:
    def test_it_has_a_row_for_each_runtime_class_of_the_review_data_in_its_order(
        self, table: Mapping[int, Row], shipped_review: ReviewData
    ) -> None:
        assert list(table) == [level.seconds for level in shipped_review.classes]

    def test_it_speaks_for_every_mode_of_the_brief(self, table: Mapping[int, Row]) -> None:
        assert {mode for row in table.values() for mode in row.passes} == {
            mode.value for mode in Mode
        }

    @pytest.mark.parametrize("mode", [mode.value for mode in Mode])
    def test_a_longer_class_keeps_every_pass_of_a_shorter_one(
        self, table: Mapping[int, Row], mode: str
    ) -> None:
        passes = [set(row.passes[mode]) for row in table.values()]

        assert all(before <= after for before, after in pairwise(passes))


class TestEachClassAndMode:
    @pytest.mark.parametrize(("mode", "base"), MODES)
    @pytest.mark.parametrize("seconds", CLASSES)
    def test_the_plan_runs_the_passes_of_the_row_in_its_order(
        self,
        review_plan_of: ReviewPlanOf,
        table: Mapping[int, Row],
        seconds: int,
        mode: str,
        base: str,
    ) -> None:
        plan = review_plan_of(piece(seconds, mode), base=base)

        assert (plan.seconds, plan.passes) == (seconds, table[seconds].passes[mode])

    @pytest.mark.parametrize(("mode", "base"), MODES)
    @pytest.mark.parametrize("seconds", CLASSES)
    def test_each_pass_is_one_judge_run(
        self, review_plan_of: ReviewPlanOf, seconds: int, mode: str, base: str
    ) -> None:
        plan = review_plan_of(piece(seconds, mode), base=base)

        assert plan.judge_runs == len(plan.passes)

    @pytest.mark.parametrize(("mode", "base"), MODES)
    @pytest.mark.parametrize("seconds", CLASSES)
    def test_the_audition_is_planned_where_the_row_has_one(
        self,
        review_plan_of: ReviewPlanOf,
        table: Mapping[int, Row],
        seconds: int,
        mode: str,
        base: str,
    ) -> None:
        plan = review_plan_of(piece(seconds, mode), base=base)
        kind = table[seconds].audition.split(";")[0]

        assert (plan.audition or NO_AUDITION).split(";")[0] == kind

    @pytest.mark.parametrize(("mode", "base"), MODES)
    @pytest.mark.parametrize("seconds", CLASSES)
    def test_no_judgement_rule_goes_unread_at_a_shallower_class(
        self, review_plan_of: ReviewPlanOf, seconds: int, mode: str, base: str
    ) -> None:
        deepest = review_plan_of(piece(CLASSES[-1], mode), base=base)

        plan = review_plan_of(piece(seconds, mode), base=base)

        assert sorted(plan.rules) == sorted(deepest.rules)

    @pytest.mark.parametrize(("runtime_s", "seconds"), EDGES)
    def test_a_runtime_takes_the_first_class_that_holds_it(
        self, review_plan_of: ReviewPlanOf, runtime_s: float, seconds: int
    ) -> None:
        plan = review_plan_of(piece(runtime_s))

        assert (plan.seconds, plan.runtime_s) == (seconds, runtime_s)


class TestNarrowedPlans:
    @pytest.mark.parametrize("seconds", CLASSES)
    def test_the_review_plan_of_one_skill_runs_some_of_the_passes_of_its_row(
        self,
        review_plan_of: ReviewPlanOf,
        table: Mapping[int, Row],
        shipped_registry: RuleRegistry,
        seconds: int,
    ) -> None:
        skills = sorted({rule.skill for rule in shipped_registry.rules if rule.check == REVIEWER})

        narrowed = {skill: review_plan_of(piece(seconds), skill=skill).passes for skill in skills}

        outside = {
            skill: passes
            for skill, passes in narrowed.items()
            if not set(passes) <= set(table[seconds].passes["generated"])
        }
        assert outside == {}

    @pytest.mark.parametrize("seconds", CLASSES)
    def test_the_review_plan_of_one_family_runs_some_of_the_passes_of_its_row(
        self,
        review_plan_of: ReviewPlanOf,
        table: Mapping[int, Row],
        shipped_families: Families,
        seconds: int,
    ) -> None:
        narrowed = {
            family: review_plan_of({**piece(seconds), "brief.family": family}).passes
            for family in shipped_families.names
        }

        outside = {
            family: passes
            for family, passes in narrowed.items()
            if not set(passes) <= set(table[seconds].passes["generated"])
        }
        assert outside == {}


class TestReadingTheSources:
    def test_a_text_without_the_heading_is_refused(self) -> None:
        with pytest.raises(ValueError, match="no heading '## Depth by runtime'"):
            depth_rows("## The passes\n")

    def test_a_table_under_another_heading_is_not_the_table(self) -> None:
        later = "## The passes\n\n| a | b |\n| - | - |\n| 1 | 2 |\n"

        with pytest.raises(ValueError, match="holds no table with a row"):
            depth_rows(f"{HEADING}\n\nNo table here.\n\n{later}")

    def test_a_table_with_other_columns_is_refused(self) -> None:
        text = f"{HEADING}\n\n| Runtime class | Passes run |\n| --- | --- |\n| 30 s | `general` |\n"

        with pytest.raises(ValueError, match="the table has the columns"):
            depth_rows(text)

    def test_a_class_that_is_no_number_of_seconds_is_refused(self) -> None:
        text = (
            f"{HEADING}\n\n| Runtime class | Generated and mixed | Footage | Audition |\n"
            "| --- | --- | --- | --- |\n| short | `general` | `general` | none |\n"
        )

        with pytest.raises(ValueError, match="'short' is not a runtime class"):
            depth_rows(text)

    def test_a_plan_line_of_an_unknown_kind_is_refused(self) -> None:
        with pytest.raises(ValueError, match="a line of an unknown kind: 'note: something new'"):
            read_plan("class 30 s (brief.runtime_s 16)\nnote: something new\n")

    def test_a_plan_without_its_judge_runs_line_is_refused(self) -> None:
        text = (
            "class 30 s (brief.runtime_s 16)\npass general: 1 rule: SCR-009\nall rules: SCR-009\n"
        )

        with pytest.raises(ValueError, match="0 lines of the kind 'runs', not one"):
            read_plan(text)

    def test_a_plan_is_read_into_its_parts(self) -> None:
        text = (
            "class 60 s (brief.runtime_s 31.5)\n"
            "pass general: 2 rules: SCR-009,SCR-010\n"
            "pass pacing: 1 rule: TIM-010\n"
            "all rules: SCR-009,SCR-010,TIM-010\n"
            "judge runs: 2\n"
        )

        assert read_plan(text) == Plan(
            60, 31.5, ("general", "pacing"), ("SCR-009", "SCR-010", "TIM-010"), 2, None
        )
