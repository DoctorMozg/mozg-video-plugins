"""The five script checks, the run of them over a script and their use as evaluators."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from check_docs import not_built_in
from dramakit.check_fountain import EVALUATORS as FOUNTAIN_EVALUATORS
from dramakit.checks import SCRIPT_CHECKS, ScriptCheck, check_script
from dramakit.findings import Issue, Severity, Status
from dramakit.fountain import Script
from dramakit.fountain_parser import parse
from dramakit.rules import Mode, Rule, RuleRegistry, Tier
from dramakit.subject import Subject

MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeIssue = Callable[..., Issue]
MakeSubject = Callable[..., Subject]

# One script for each check that makes it find a fault, so that no check is added unproven.
TRIGGERS = {
    "fountain.parses": "",
    "fountain.no_metadata": "Mara waits. [[a note]]",
    "fountain.inner_states": "Mara feels sad.",
    "fountain.camera_words": "The camera pans left.",
    "fountain.speakers_labelled": 'Joe says "hello there".',
}
EXAMPLES = ["harbour-morning", "kitchen-recap"]
EVERYTHING = '[[a note]]\n\nThe camera pans left. Mara feels sad.\nJoe says "hello there".'


def issue_check(*issues: Issue) -> ScriptCheck:
    return lambda script: list(issues)


def faulty_check(script: Script) -> list[Issue]:
    raise RuntimeError("a bug in the check")


@pytest.fixture
def rule_of_check(shipped_registry: RuleRegistry) -> Mapping[str, Rule]:
    return {rule.check: rule for rule in shipped_registry.rules if rule.runnable}


class TestTheChecks:
    def test_the_names_are_those_of_the_five_fountain_checks(self) -> None:
        assert set(SCRIPT_CHECKS) == set(TRIGGERS)

    def test_the_table_cannot_be_changed_at_run_time(self) -> None:
        with pytest.raises(TypeError):
            SCRIPT_CHECKS["fountain.extra"] = issue_check()  # type: ignore[index]

    @pytest.mark.parametrize(("name", "text"), TRIGGERS.items())
    def test_each_check_is_the_one_its_rule_names(
        self,
        shipped_registry: RuleRegistry,
        rule_of_check: Mapping[str, Rule],
        name: str,
        text: str,
    ) -> None:
        findings = check_script(shipped_registry, parse(text))

        assert {finding.rule for finding in findings} == {rule_of_check[name].id}


class TestTheGroup:
    def test_every_declared_fountain_check_is_built(self, shipped_registry: RuleRegistry) -> None:
        assert not_built_in(shipped_registry, "fountain") == frozenset()


class TestAsEvaluators:
    def test_the_evaluators_are_the_five_checks(self) -> None:
        assert set(FOUNTAIN_EVALUATORS) == set(SCRIPT_CHECKS)

    @pytest.mark.parametrize(("name", "text"), TRIGGERS.items())
    def test_an_evaluator_runs_its_check_on_the_script_of_the_subject(
        self, make_subject: MakeSubject, name: str, text: str
    ) -> None:
        subject = make_subject(script=text)

        assert FOUNTAIN_EVALUATORS[name](subject) == SCRIPT_CHECKS[name](subject.script)

    @pytest.mark.parametrize(("name", "text"), TRIGGERS.items())
    def test_an_evaluator_finds_what_its_check_finds(
        self, make_subject: MakeSubject, name: str, text: str
    ) -> None:
        assert FOUNTAIN_EVALUATORS[name](make_subject(script=text)) != []

    def test_the_script_of_an_example_has_nothing_for_any_evaluator(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert [name for name, run in FOUNTAIN_EVALUATORS.items() if run(subject)] == []


class TestTheShippedExamples:
    @pytest.mark.parametrize("name", EXAMPLES)
    def test_a_script_of_the_contract_has_no_finding(
        self, shipped_registry: RuleRegistry, examples_dir: Path, name: str
    ) -> None:
        text = (examples_dir / f"{name}.fountain").read_text(encoding="utf-8")

        assert check_script(shipped_registry, parse(text, f"{name}.fountain")) == []


class TestRunningTheChecks:
    def test_a_clean_script_has_no_finding(self, shipped_registry: RuleRegistry) -> None:
        assert check_script(shipped_registry, parse("INT. PIER - DAY\n\nMara waits.")) == []

    def test_an_empty_file_is_one_error_of_the_parse_rule(
        self, shipped_registry: RuleRegistry
    ) -> None:
        [finding] = check_script(shipped_registry, parse("", "empty.fountain"))

        assert (finding.rule, finding.severity, finding.path) == (
            "SCR-001",
            Severity.ERROR,
            "empty.fountain",
        )

    def test_every_rule_with_a_check_finds_its_fault_down_the_script(
        self, shipped_registry: RuleRegistry
    ) -> None:
        findings = check_script(shipped_registry, parse(EVERYTHING, "pier.fountain"))

        assert [(f.rule, f.severity.value, f.path) for f in findings] == [
            ("SCR-002", "error", "pier.fountain:1"),
            ("SCR-003", "warning", "pier.fountain:3"),
            ("SCR-004", "warning", "pier.fountain:3"),
            ("DLG-012", "warning", "pier.fountain:4"),
        ]

    def test_findings_on_one_line_follow_the_ids_of_the_rules_not_the_names_of_the_checks(
        self, make_rule: MakeRule, make_registry: MakeRegistry
    ) -> None:
        registry = make_registry(
            rules=(
                make_rule(id="SCR-001", tier=Tier.CRAFT, check="fountain.inner_states"),
                make_rule(id="SCR-002", tier=Tier.CRAFT, check="fountain.camera_words"),
            )
        )

        findings = check_script(registry, parse("The camera pans left. Mara feels sad."))

        assert [finding.rule for finding in findings] == ["SCR-001", "SCR-002"]

    @pytest.mark.parametrize(
        ("check", "tier"),
        [
            ("budget.scene_sum", Tier.STRUCTURAL),
            ("budget.window", Tier.CRAFT),
            ("reviewer", Tier.CRAFT),
            ("none", Tier.TASTE),
        ],
    )
    def test_a_rule_whose_check_is_not_built_gives_nothing(
        self, make_rule: MakeRule, make_registry: MakeRegistry, check: str, tier: Tier
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=tier, check=check),))

        assert check_script(registry, parse(EVERYTHING)) == []

    @pytest.mark.parametrize(
        ("tier", "severity"),
        [
            (Tier.STRUCTURAL, Severity.ERROR),
            (Tier.REVIEWED, Severity.ERROR),
            (Tier.CRAFT, Severity.WARNING),
            (Tier.TASTE, Severity.INFO),
        ],
    )
    def test_a_finding_is_as_severe_as_the_tier_of_its_rule_allows(
        self,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        make_issue: MakeIssue,
        tier: Tier,
        severity: Severity,
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=tier, check="fountain.fake"),))

        [finding] = check_script(
            registry, parse("Mara waits."), checks={"fountain.fake": issue_check(make_issue())}
        )

        assert finding.severity is severity

    def test_a_finding_carries_the_issue_and_the_rule(
        self, make_rule: MakeRule, make_registry: MakeRegistry, make_issue: MakeIssue
    ) -> None:
        rule = make_rule(id="SCR-004", tier=Tier.CRAFT, check="fountain.fake", skill="drama-story")
        registry = make_registry(rules=(rule,))
        issue = make_issue()

        [finding] = check_script(
            registry, parse("Mara waits."), checks={"fountain.fake": issue_check(issue)}
        )

        assert (
            finding.rule,
            finding.tier,
            finding.skill,
            finding.status,
            finding.path,
            finding.message,
            finding.quote,
            finding.fix_kind,
            finding.suggested_fix,
        ) == (
            "SCR-004",
            "craft_default",
            "drama-story",
            Status.VERIFIED,
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        )

    def test_every_issue_of_a_check_is_a_finding(
        self, make_rule: MakeRule, make_registry: MakeRegistry, make_issue: MakeIssue
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=Tier.CRAFT, check="fountain.fake"),))
        other = make_issue(path="pier.fountain:9", fix_kind=None, suggested_fix=None)

        findings = check_script(
            registry,
            parse("Mara waits."),
            checks={"fountain.fake": issue_check(make_issue(), other)},
        )

        assert [finding.path for finding in findings] == ["pier.fountain:3", "pier.fountain:9"]

    def test_the_checks_given_replace_the_built_ones(self, shipped_registry: RuleRegistry) -> None:
        assert check_script(shipped_registry, parse(EVERYTHING), checks={}) == []

    def test_a_check_that_fails_is_not_hidden(
        self, make_rule: MakeRule, make_registry: MakeRegistry
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=Tier.CRAFT, check="fountain.fake"),))

        with pytest.raises(RuntimeError, match="a bug in the check"):
            check_script(registry, parse("Mara waits."), checks={"fountain.fake": faulty_check})


class TestTheModeOfTheBrief:
    @pytest.fixture
    def only_generated(self, make_rule: MakeRule, make_registry: MakeRegistry) -> RuleRegistry:
        rule = make_rule(tier=Tier.CRAFT, check="fountain.fake", modes=(Mode.GENERATED,))
        return make_registry(rules=(rule,))

    @pytest.mark.parametrize(("mode", "count"), [(None, 1), (Mode.GENERATED, 1), (Mode.FOOTAGE, 0)])
    def test_a_rule_of_one_mode_runs_for_it_and_for_no_mode(
        self, only_generated: RuleRegistry, make_issue: MakeIssue, mode: Mode | None, count: int
    ) -> None:
        findings = check_script(
            only_generated,
            parse("Mara waits."),
            mode,
            {"fountain.fake": issue_check(make_issue())},
        )

        assert len(findings) == count

    @pytest.mark.parametrize("mode", [None, *Mode])
    def test_a_rule_of_every_mode_runs_for_any_mode(
        self,
        make_rule: MakeRule,
        make_registry: MakeRegistry,
        make_issue: MakeIssue,
        mode: Mode | None,
    ) -> None:
        registry = make_registry(rules=(make_rule(tier=Tier.CRAFT, check="fountain.fake"),))

        findings = check_script(
            registry, parse("Mara waits."), mode, {"fountain.fake": issue_check(make_issue())}
        )

        assert len(findings) == 1


class TestTheLog:
    def test_the_run_says_how_many_checks_ran_and_how_many_faults_they_found(
        self, shipped_registry: RuleRegistry, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dramakit.checks"):
            check_script(shipped_registry, parse(EVERYTHING, "pier.fountain"))

        assert [record.getMessage() for record in caplog.records] == [
            "5 checks ran on pier.fountain and found 4 faults"
        ]
