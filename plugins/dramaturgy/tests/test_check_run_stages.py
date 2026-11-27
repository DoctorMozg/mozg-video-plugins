"""A run up to a stage: later rules are counted, and a check of a part not written is skipped."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.check_run import Checker, CheckInputs, CheckRun
from dramakit.findings import Issue
from dramakit.package import Package
from dramakit.rules import Rule, RuleRegistry
from dramakit.stages import stage_named
from dramakit.subject import Evaluator, Subject
from stage_docs import SKILLS, cut, read_at

MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeDocument = Callable[..., Json]
MakePackage = Callable[..., Package]
MakeSubject = Callable[..., Subject]

REVIEW = "drama-review"

# One rule per skill, in the order of the stages; the review's comes before the package's.
RULE_OF = {
    "brief": ("TIM-001", "budget.of_brief"),
    "story": ("TIM-002", "budget.of_story"),
    "bible": ("TIM-003", "budget.of_bible"),
    "script": ("TIM-004", "budget.of_script"),
    "shots": ("TIM-005", "budget.of_shots"),
    "audio": ("TIM-006", "budget.of_audio"),
    REVIEW: ("TIM-007", "budget.of_review"),
    "package": ("TIM-008", "budget.of_package"),
}


class Counting:
    """An evaluator that finds nothing and counts how often it was asked."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, subject: Subject) -> list[Issue]:
        self.calls += 1
        return []


def reading(member: str) -> Evaluator:
    """An evaluator that only reads a member of the package."""

    def check(subject: Subject) -> list[Issue]:
        getattr(subject.package, member)
        return []

    return check


def reading_the_script(subject: Subject) -> list[Issue]:
    subject.script  # noqa: B018
    return []


def ids(stages: Sequence[str]) -> list[str]:
    return [RULE_OF[stage][0] for stage in stages]


def rule_ids(result: CheckRun) -> list[str]:
    return [ref.rule for ref in result.ran]


@pytest.fixture
def evaluators() -> dict[str, Counting]:
    return {check: Counting() for _, check in RULE_OF.values()}


@pytest.fixture
def registry(make_registry: MakeRegistry, make_check_rule: MakeRule) -> RuleRegistry:
    rules = [
        make_check_rule(rule_id, check, skill=REVIEW if stage == REVIEW else SKILLS[stage])
        for stage, (rule_id, check) in RULE_OF.items()
    ]
    return make_registry(rules=tuple(rules), skills=(*SKILLS.values(), REVIEW))


@pytest.fixture
def run_stage(
    registry: RuleRegistry,
    shipped_catalog: Catalog,
    evaluators: dict[str, Counting],
    make_document: MakeDocument,
) -> Callable[..., CheckRun]:
    """Runs the evaluators over the harbour example written up to `stage`."""

    def run(
        stage: str,
        *,
        instead: Mapping[str, Evaluator] | None = None,
        unbuilt: Collection[str] = (),
        rules: RuleRegistry | None = None,
        groups: Collection[str] | None = None,
    ) -> CheckRun:
        package = read_at(cut(make_document(), stage), stage)
        every: dict[str, Evaluator] = {**evaluators, **(instead or {})}
        built = {check: each for check, each in every.items() if check not in unbuilt}
        inputs = CheckInputs(stage=stage_named(stage), groups=groups)
        return Checker(rules or registry, shipped_catalog, built).run(package, inputs)

    return run


class TestWhatTheStageSelects:
    def test_the_rules_up_to_the_stage_run_with_those_of_the_review(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("story")

        assert rule_ids(result) == ids(["brief", "story", REVIEW])

    def test_the_rules_of_the_stages_after_it_are_counted_and_not_run(
        self, run_stage: Callable[..., CheckRun], evaluators: dict[str, Counting]
    ) -> None:
        result = run_stage("story")

        assert result.later == tuple(ids(["bible", "script", "shots", "audio", "package"]))
        assert result.stage == "story"
        assert [evaluators[RULE_OF[stage][1]].calls for stage in ("bible", "package")] == [0, 0]

    def test_the_last_stage_runs_every_rule(self, run_stage: Callable[..., CheckRun]) -> None:
        result = run_stage("package")

        assert (len(result.ran), result.later) == (len(RULE_OF), ())

    def test_a_run_without_a_stage_runs_every_rule_and_names_no_stage(
        self,
        registry: RuleRegistry,
        shipped_catalog: Catalog,
        evaluators: dict[str, Counting],
        make_subject: MakeSubject,
    ) -> None:
        subject = make_subject()
        checker = Checker(registry, shipped_catalog, evaluators)

        result = checker.run(subject.package, CheckInputs(script=subject.script))

        assert (len(result.ran), result.later, result.stage) == (len(RULE_OF), (), None)

    def test_a_package_that_holds_every_part_is_still_checked_up_to_the_stage_only(
        self,
        registry: RuleRegistry,
        shipped_catalog: Catalog,
        evaluators: dict[str, Counting],
        make_package: MakePackage,
    ) -> None:
        checker = Checker(registry, shipped_catalog, evaluators)

        result = checker.run(make_package(), CheckInputs(stage=stage_named("brief")))

        assert rule_ids(result) == ids(["brief", REVIEW])
        assert len(result.later) == len(RULE_OF) - 2

    def test_a_later_rule_is_counted_even_when_its_check_is_not_built(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("brief", unbuilt=["budget.of_shots"])

        assert "TIM-005" in result.later
        assert result.not_built == ()

    def test_a_rule_due_whose_check_is_not_built_is_reported_as_such(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("brief", unbuilt=["budget.of_brief"])

        assert [ref.rule for ref in result.not_built] == ["TIM-001"]
        assert "TIM-001" not in result.later

    def test_the_groups_narrow_the_rules_left_for_later_too(
        self,
        run_stage: Callable[..., CheckRun],
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
    ) -> None:
        rules = (
            make_check_rule("TIM-001", "budget.of_brief", skill="drama-brief"),
            make_check_rule("TIM-002", "plan.of_shots", skill="drama-shots"),
            make_check_rule("TIM-003", "budget.of_audio", skill="drama-audio"),
        )
        small = make_registry(rules=rules, skills=("drama-brief", "drama-shots", "drama-audio"))

        result = run_stage("brief", rules=small, groups=["plan"])

        assert (result.ran, result.later) == ((), ("TIM-002",))

    def test_a_skill_that_writes_no_stage_is_refused_when_a_stage_is_asked_for(
        self,
        run_stage: Callable[..., CheckRun],
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
    ) -> None:
        rule = make_check_rule("TIM-001", "budget.of_brief", skill="drama-poetry")
        poetry = make_registry(rules=(rule,), skills=("drama-poetry",))

        with pytest.raises(ValueError, match="the skill 'drama-poetry' writes no stage"):
            run_stage("brief", rules=poetry)


class TestAPartNotWrittenYet:
    def test_a_check_that_reads_a_part_not_written_is_skipped_with_the_reason(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("story", instead={"budget.of_story": reading("shots")})

        assert [(skip.rule, skip.reason) for skip in result.skipped] == [
            ("TIM-002", "shots is not written yet: the stage shots (skill drama-shots) writes it")
        ]
        assert "TIM-002" not in rule_ids(result)

    def test_the_check_that_reads_only_what_is_written_runs(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("story", instead={"budget.of_story": reading("brief")})

        assert (result.skipped, "TIM-002" in rule_ids(result)) == ((), True)

    def test_a_check_that_reads_the_script_before_it_is_read_is_skipped_with_the_reason(
        self, run_stage: Callable[..., CheckRun]
    ) -> None:
        result = run_stage("story", instead={"budget.of_story": reading_the_script})

        assert [skip.reason for skip in result.skipped] == [
            "the Fountain script is not read yet: the stage script (skill drama-script) writes it"
        ]

    def test_a_check_may_read_the_script_when_the_run_has_it(
        self,
        registry: RuleRegistry,
        shipped_catalog: Catalog,
        evaluators: dict[str, Counting],
        make_subject: MakeSubject,
    ) -> None:
        subject = make_subject()
        checker = Checker(
            registry, shipped_catalog, {**evaluators, "budget.of_story": reading_the_script}
        )

        result = checker.run(
            subject.package, CheckInputs(script=subject.script, stage=stage_named("story"))
        )

        assert result.skipped == ()

    def test_a_waiver_recorded_at_an_item_of_a_part_not_written_does_not_stop_the_run(
        self,
        registry: RuleRegistry,
        shipped_catalog: Catalog,
        evaluators: dict[str, Counting],
        make_document: MakeDocument,
    ) -> None:
        edits = {"tail.findings[0].rule": "TIM-001", "tail.findings[0].path": "shots[s03].action"}
        package = read_at(cut(make_document(edits), "brief"), "brief")

        result = Checker(registry, shipped_catalog, evaluators).run(
            package, CheckInputs(stage=stage_named("brief"))
        )

        assert rule_ids(result) == ids(["brief", REVIEW])


class TestTheInputsOfARun:
    def test_a_run_on_the_whole_package_needs_its_script(self) -> None:
        with pytest.raises(ValueError, match="a run on the whole package needs its script"):
            CheckInputs()

    def test_a_run_up_to_a_stage_may_have_no_script(self) -> None:
        assert CheckInputs(stage=stage_named("brief")).script is None

    def test_the_inputs_cannot_be_changed(self) -> None:
        inputs = CheckInputs(stage=stage_named("brief"))

        with pytest.raises(AttributeError):
            inputs.stage = None  # type: ignore[misc]
