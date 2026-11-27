"""What the runner hands the checks beyond the package: files it read, rules a person judges."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.check_run import Checker, CheckInputs
from dramakit.evidence import Binds
from dramakit.findings import Issue
from dramakit.package_source import PackageSource
from dramakit.rules import Rule, RuleRegistry
from dramakit.stages import stage_named
from dramakit.subject import Subject

MakeSubject = Callable[..., Subject]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]


class Recorder:
    """An evaluator that finds nothing and keeps the subjects it was given."""

    def __init__(self) -> None:
        self.seen: list[Subject] = []

    def __call__(self, subject: Subject) -> list[Issue]:
        self.seen.append(subject)
        return []

    @property
    def subject(self) -> Subject:
        return self.seen[0]


@pytest.fixture
def source() -> PackageSource:
    return PackageSource.of({"package_id": "harbour-morning"}, b"INT. HARBOUR - DAWN\n")


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


def run_once(
    registry: RuleRegistry,
    catalog: Catalog,
    recorder: Recorder,
    subject: Subject,
    source: PackageSource | None,
) -> None:
    evaluators = {rule.check: recorder for rule in registry.rules if rule.runnable}
    Checker(registry, catalog, evaluators).run(
        subject.package, CheckInputs(script=subject.script, source=source)
    )


class TestTheFilesTheCommandRead:
    def test_the_source_of_the_run_reaches_the_check(
        self,
        make_registry: MakeRegistry,
        make_subject: MakeSubject,
        recorder: Recorder,
        source: PackageSource,
    ) -> None:
        subject = make_subject()

        run_once(make_registry(), subject.catalog, recorder, subject, source)

        assert recorder.subject.source is source

    def test_a_run_that_read_no_files_hands_in_no_source(
        self, make_registry: MakeRegistry, make_subject: MakeSubject, recorder: Recorder
    ) -> None:
        subject = make_subject()

        run_once(make_registry(), subject.catalog, recorder, subject, None)

        assert recorder.subject.source is None


class TestTheSubject:
    def test_every_check_of_a_run_is_handed_the_same_subject(
        self, shipped_registry: RuleRegistry, make_subject: MakeSubject, recorder: Recorder
    ) -> None:
        subject = make_subject()

        run_once(shipped_registry, subject.catalog, recorder, subject, None)

        assert {id(each) for each in recorder.seen} == {id(recorder.seen[0])}

    def test_the_run_has_several_checks_to_hand_it_to(
        self, shipped_registry: RuleRegistry, make_subject: MakeSubject, recorder: Recorder
    ) -> None:
        subject = make_subject()

        run_once(shipped_registry, subject.catalog, recorder, subject, None)

        assert len(recorder.seen) > 1


class TestTheRulesAPersonDecides:
    def test_a_rule_that_only_a_reviewer_decides_is_handed_in_and_a_scripted_one_is_not(
        self,
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
        make_subject: MakeSubject,
        recorder: Recorder,
    ) -> None:
        rules = (make_check_rule("SHT-011"), make_check_rule("SHT-012", "reviewer"))
        subject = make_subject()

        run_once(make_registry(rules=rules), subject.catalog, recorder, subject, None)

        assert recorder.subject.judged == frozenset({"SHT-012"})

    def test_a_registry_with_no_reviewer_rule_hands_in_an_empty_set_not_none(
        self, make_registry: MakeRegistry, make_subject: MakeSubject, recorder: Recorder
    ) -> None:
        subject = make_subject()

        run_once(make_registry(), subject.catalog, recorder, subject, None)

        assert recorder.subject.judged == frozenset()

    def test_a_reviewer_rule_of_another_family_is_handed_in_as_well(
        self,
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
        make_subject: MakeSubject,
        recorder: Recorder,
    ) -> None:
        rules = (
            make_check_rule("SHT-011"),
            make_check_rule("SHT-012", "reviewer", applies_to=("narrative",)),
        )
        subject = make_subject()

        run_once(make_registry(rules=rules), subject.catalog, recorder, subject, None)

        assert recorder.subject.judged == frozenset({"SHT-012"})

    def test_the_shipped_rules_of_the_package_area_that_a_reviewer_decides_are_handed_in(
        self, shipped_registry: RuleRegistry, make_subject: MakeSubject, recorder: Recorder
    ) -> None:
        subject = make_subject()

        run_once(shipped_registry, subject.catalog, recorder, subject, None)

        judged = recorder.subject.judged or frozenset()
        assert ({"PKG-009", "PKG-010"} <= judged, {"PKG-011", "SHT-011"} & judged) == (True, set())


class TestTheChecksOfTheRun:
    """The checks the run puts to the package, which a check can leave a fault to."""

    @pytest.fixture
    def scheduled(
        self, make_registry: MakeRegistry, make_check_rule: MakeRule, make_subject: MakeSubject
    ) -> Callable[..., frozenset[str] | None]:
        def run(
            rules: tuple[Rule, ...],
            *,
            built: tuple[str, ...],
            groups: tuple[str, ...] | None = None,
            stage: str | None = None,
        ) -> frozenset[str] | None:
            subject = make_subject()
            recorder = Recorder()
            checker = Checker(
                make_registry(rules=rules), subject.catalog, {check: recorder for check in built}
            )
            inputs = CheckInputs(
                script=None if stage else subject.script,
                groups=groups,
                stage=stage_named(stage) if stage else None,
            )
            checker.run(subject.package, inputs)
            return recorder.subject.scheduled if recorder.seen else None

        return run

    def test_every_built_check_of_a_due_rule_is_in_it(
        self, scheduled: Callable[..., frozenset[str] | None], make_check_rule: MakeRule
    ) -> None:
        rules = (make_check_rule("SHT-011", "plan.uniform"), make_check_rule("SHT-012", "plan.mix"))

        assert scheduled(rules, built=("plan.uniform", "plan.mix")) == frozenset(
            {"plan.uniform", "plan.mix"}
        )

    def test_a_check_that_is_not_built_is_left_out(
        self, scheduled: Callable[..., frozenset[str] | None], make_check_rule: MakeRule
    ) -> None:
        rules = (make_check_rule("SHT-011", "plan.uniform"), make_check_rule("SHT-012", "plan.mix"))

        assert scheduled(rules, built=("plan.uniform",)) == frozenset({"plan.uniform"})

    def test_a_check_bound_to_something_the_brief_does_not_use_is_left_out(
        self, scheduled: Callable[..., frozenset[str] | None], make_check_rule: MakeRule
    ) -> None:
        rules = (
            make_check_rule("SHT-011", "plan.uniform"),
            make_check_rule("SHT-012", "plan.mix", binds=Binds(model="other")),
        )

        assert scheduled(rules, built=("plan.uniform", "plan.mix")) == frozenset({"plan.uniform"})

    def test_a_group_not_asked_for_is_left_out(
        self, scheduled: Callable[..., frozenset[str] | None], make_check_rule: MakeRule
    ) -> None:
        rules = (
            make_check_rule("SHT-011", "plan.uniform"),
            make_check_rule("SHT-012", "ledger.mix"),
        )

        assert scheduled(
            rules, built=("plan.uniform", "ledger.mix"), groups=("plan",)
        ) == frozenset({"plan.uniform"})

    def test_a_rule_of_a_stage_after_the_one_asked_for_is_left_out(
        self, scheduled: Callable[..., frozenset[str] | None], make_check_rule: MakeRule
    ) -> None:
        rules = (
            make_check_rule("SCR-011", "plan.early", skill="drama-story"),
            make_check_rule("SHT-012", "plan.late", skill="drama-shots"),
        )

        assert scheduled(rules, built=("plan.early", "plan.late"), stage="story") == frozenset(
            {"plan.early"}
        )

    def test_a_subject_made_for_a_check_alone_names_no_run(self, make_subject: MakeSubject) -> None:
        subject = make_subject()

        assert (subject.scheduled, subject.runs("plan.uniform")) == (None, False)

    @pytest.mark.parametrize(("check", "expected"), [("plan.uniform", True), ("plan.mix", False)])
    def test_a_subject_says_whether_its_run_puts_the_package_to_a_check(
        self, make_subject: MakeSubject, check: str, expected: bool
    ) -> None:
        subject = replace(make_subject(), scheduled=frozenset({"plan.uniform"}))

        assert subject.runs(check) is expected
