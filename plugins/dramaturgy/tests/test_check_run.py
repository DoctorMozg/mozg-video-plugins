"""The run of the checks over one package: which rules apply, what is skipped, waived or ordered."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping, Sequence

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from check_docs import HARBOUR_WAIVED_QUOTE, breaks, finds, finds_nothing, lacks, waived_issue
from dramakit.catalog import Catalog
from dramakit.check_run import Checker, CheckInputs, CheckRef, CheckRun, Skipped
from dramakit.errors import CheckError, DramaError
from dramakit.evidence import Binds
from dramakit.findings import Issue, Severity, Status, Waiver, WaiverBy
from dramakit.package_artifact import Artifact
from dramakit.package_inputs import read_artifact
from dramakit.rules import Mode, Override, RaisedOn, Rule, RuleRegistry, Tier
from dramakit.subject import Evaluator, Subject

MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeIssue = Callable[..., Issue]
MakeSubject = Callable[..., Subject]
RunChecker = Callable[..., CheckRun]

# The waiver that harbour-morning records for a craft rule, on the path the rule's issue has.
HARBOUR_WAIVER = Waiver(
    "A 16 second piece at the 4 second floor holds four shots, and no beat needs more than one.",
    "2026-10-24",
)


@pytest.fixture
def run_checker(make_registry: MakeRegistry, make_subject: MakeSubject) -> RunChecker:
    """Runs evaluators for rules over the example package; the edits are those of `make_subject`."""

    def run(
        rules: Sequence[Rule],
        evaluators: Mapping[str, Evaluator],
        *,
        edits: Mapping[str, object] | None = None,
        base: str = "plain",
        groups: Collection[str] | None = None,
        artifact: Artifact | None = None,
    ) -> CheckRun:
        subject = make_subject(edits, base=base)
        registry = make_registry(rules=tuple(sorted(rules, key=lambda rule: rule.id)))
        return Checker(registry, subject.catalog, evaluators).run(
            subject.package, CheckInputs(script=subject.script, groups=groups, artifact=artifact)
        )

    return run


class TestWhichChecksRun:
    def test_a_check_with_an_evaluator_runs(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker(
            [make_check_rule("TIM-001", "budget.scene_sum")], {"budget.scene_sum": finds_nothing}
        )

        assert (result.findings, result.ran, result.not_built, result.skipped) == (
            (),
            (CheckRef("TIM-001", "budget.scene_sum"),),
            (),
            (),
        )

    def test_a_check_without_an_evaluator_is_not_built_yet(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule("TIM-001", "budget.scene_sum")], {})

        assert (result.ran, result.not_built) == ((), (CheckRef("TIM-001", "budget.scene_sum"),))

    @pytest.mark.parametrize("check", ["reviewer", "none"])
    def test_a_rule_that_no_script_decides_is_neither_run_nor_listed(
        self, run_checker: RunChecker, make_check_rule: MakeRule, check: str
    ) -> None:
        result = run_checker([make_check_rule(check=check)], {})

        assert (result.ran, result.not_built, result.skipped) == ((), (), ())

    def test_the_checks_come_in_the_order_of_the_rules(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rules = [
            make_check_rule("SHT-002", "plan.b"),
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("TIM-001", "budget.c"),
        ]

        result = run_checker(rules, {"plan.b": finds_nothing, "budget.c": finds_nothing})

        assert [ref.rule for ref in result.ran] == ["SHT-002", "TIM-001"]
        assert [ref.rule for ref in result.not_built] == ["DLG-001"]

    def test_an_evaluator_that_no_rule_names_is_not_run(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        result = run_checker([make_check_rule()], {"plan.other": finds(make_issue())})

        assert (result.findings, result.ran) == ((), ())


class TestScopeOfARule:
    def test_a_rule_of_another_mode_is_left_out_without_a_word(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule(modes=(Mode.FOOTAGE,))

        result = run_checker([rule], {"plan.uniform": finds_nothing})

        assert (result.ran, result.not_built, result.skipped) == ((), (), ())

    def test_a_rule_of_the_mode_of_the_brief_is_in_scope(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule(modes=(Mode.FOOTAGE,))

        result = run_checker([rule], {"plan.uniform": finds_nothing}, base="plain-kitchen")

        assert result.ran == (CheckRef("SHT-011", "plan.uniform"),)

    def test_a_rule_of_another_family_is_left_out_without_a_word(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule(applies_to=("narrative",))

        result = run_checker([rule], {})

        assert (result.ran, result.not_built, result.skipped) == ((), (), ())

    def test_a_rule_of_the_family_of_the_brief_is_in_scope(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule(applies_to=("social",))], {})

        assert result.not_built == (CheckRef("SHT-011", "plan.uniform"),)

    def test_a_family_the_plugin_has_no_parameters_for_ends_the_run(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        with pytest.raises(DramaError) as refused:
            run_checker([make_check_rule()], {}, edits={"brief.family": "documentary"})

        assert str(refused.value) == (
            "the brief of harbour-morning names the family 'documentary', which the plugin has no "
            "parameters for; the families are "
            "['narrative', 'social', 'ad', 'explainer', 'music-video']"
        )


class TestGroups:
    @pytest.fixture
    def three_groups(self, make_check_rule: MakeRule) -> list[Rule]:
        return [
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("SHT-001", "plan.b"),
            make_check_rule("TIM-001", "budget.c"),
        ]

    def test_only_the_groups_asked_for_run(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        evaluators = {"speech.a": finds_nothing, "plan.b": finds_nothing, "budget.c": finds_nothing}

        result = run_checker(three_groups, evaluators, groups={"plan", "budget"})

        assert [ref.check for ref in result.ran] == ["plan.b", "budget.c"]

    def test_the_groups_asked_for_leave_out_the_checks_not_built_of_the_others(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        result = run_checker(three_groups, {}, groups={"speech"})

        assert [ref.check for ref in result.not_built] == ["speech.a"]

    def test_no_groups_given_means_every_group(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        result = run_checker(three_groups, {}, groups=None)

        assert len(result.not_built) == 3

    def test_an_empty_choice_of_groups_runs_nothing(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        result = run_checker(three_groups, {}, groups=set())

        assert (result.ran, result.not_built) == ((), ())

    def test_a_group_no_rule_declares_is_refused_with_the_groups_there_are(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        with pytest.raises(ValueError, match="unknown check group") as refused:
            run_checker(three_groups, {}, groups={"plan", "nope"})

        assert (
            str(refused.value)
            == "unknown check group 'nope'; choose from ['budget', 'plan', 'speech']"
        )

    def test_the_first_group_that_is_not_declared_is_named_whatever_the_order_of_asking(
        self, run_checker: RunChecker, three_groups: list[Rule]
    ) -> None:
        with pytest.raises(ValueError, match="unknown check group 'nope'"):
            run_checker(three_groups, {}, groups=["zzz", "nope"])

    def test_the_groups_are_those_of_the_checks_a_script_decides(
        self, make_registry: MakeRegistry, make_check_rule: MakeRule, shipped_catalog: Catalog
    ) -> None:
        rules = (
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("SHT-001", "reviewer"),
            make_check_rule("TIM-001", "budget.c"),
        )
        checker = Checker(make_registry(rules=rules), shipped_catalog, {})

        assert checker.groups() == ("budget", "speech")


class TestFindings:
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
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        tier: Tier,
        severity: Severity,
    ) -> None:
        rule = make_check_rule(tier=tier)

        [finding] = run_checker([rule], {"plan.uniform": finds(make_issue())}).findings

        assert (finding.severity, finding.tier) == (severity, tier.value)

    @pytest.mark.parametrize(
        ("profile", "severity"),
        [
            ("h3-max@1", Severity.ERROR),
            ("seedance-2.5@1", Severity.WARNING),
            (None, Severity.WARNING),
        ],
    )
    def test_a_rule_raised_on_the_profile_of_the_brief_finds_at_the_raised_severity(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        profile: str | None,
        severity: Severity,
    ) -> None:
        rule = make_check_rule(raised_on=(RaisedOn("h3-max", Severity.ERROR),))

        [finding] = run_checker(
            [rule],
            {"plan.uniform": finds(make_issue())},
            edits={"brief.generator_profile": profile},
        ).findings

        assert (finding.severity, finding.tier) == (severity, "craft_default")

    def test_a_raised_error_stands_under_the_agents_waiver(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rule = make_check_rule(raised_on=(RaisedOn("h3-max", Severity.ERROR),))
        edits = {"brief.generator_profile": "h3-max@1"}

        result = run_checker([rule], {"plan.uniform": finds(waived_issue(make_issue))}, edits=edits)

        [finding] = result.findings
        assert (finding.severity, finding.waiver, finding.blocking) == (Severity.ERROR, None, True)
        assert len(result.notes) == 1
        assert "is not the user's, and only the user waives an error" in result.notes[0]

    def test_a_finding_carries_the_rule_and_the_issue(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = make_issue(path="shots")
        rule = make_check_rule(skill="drama-story")

        [finding] = run_checker([rule], {"plan.uniform": finds(issue)}).findings

        assert (
            finding.rule,
            finding.skill,
            finding.status,
            finding.path,
            finding.message,
            finding.quote,
            finding.fix_kind,
            finding.suggested_fix,
        ) == (
            "SHT-011",
            "drama-story",
            Status.VERIFIED,
            "shots",
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        )

    def test_every_issue_of_a_check_is_a_finding(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issues = [make_issue(path="shots[0]"), make_issue(path="shots[1]")]

        result = run_checker([make_check_rule()], {"plan.uniform": finds(*issues)})

        assert [finding.path for finding in result.findings] == ["shots[0]", "shots[1]"]

    def test_the_findings_are_in_the_order_of_the_package_not_of_the_checks(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        paths = [
            "shots[10]",
            "shots[2]",
            "narration[0]",
            "harbour-morning.fountain:3",
            "brief.runtime_s",
        ]
        rule = make_check_rule()

        result = run_checker([rule], {"plan.uniform": finds(*(make_issue(path=p) for p in paths))})

        assert [finding.path for finding in result.findings] == [
            "brief.runtime_s",
            "harbour-morning.fountain:3",
            "shots[2]",
            "shots[10]",
            "narration[0]",
        ]

    def test_findings_in_one_place_follow_the_ids_of_the_rules(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rules = [make_check_rule("TIM-001", "plan.b"), make_check_rule("DLG-001", "plan.a")]
        evaluators = {name: finds(make_issue(path="shots")) for name in ("plan.a", "plan.b")}

        result = run_checker(rules, evaluators)

        assert [finding.rule for finding in result.findings] == ["DLG-001", "TIM-001"]


class TestBoundRules:
    @pytest.mark.parametrize(
        ("binds", "edits", "reason"),
        [
            (
                Binds(model="other"),
                {},
                "bound to the generator profile other; the brief uses seedance-2.5",
            ),
            (
                Binds(voice="other"),
                {},
                "bound to the voice profile other; the brief uses eleven_v3",
            ),
            (
                Binds(language="de"),
                {},
                "bound to the language de; the brief is written in en",
            ),
            (
                Binds(model="seedance-2.5"),
                {"brief.generator_profile": None},
                "bound to the generator profile seedance-2.5; the brief names no generator profile",
            ),
            (
                Binds(voice="eleven_v3"),
                {"brief.voice_profile": None},
                "bound to the voice profile eleven_v3; the brief names no voice profile",
            ),
            (
                Binds(model="seedance-2.5"),
                {"brief.generator_profile": "@1"},
                "bound to the generator profile seedance-2.5; the brief names no generator profile",
            ),
            (
                Binds(model="a", voice="b", language="de"),
                {},
                "bound to the generator profile a; the brief uses seedance-2.5; "
                "bound to the voice profile b; the brief uses eleven_v3; "
                "bound to the language de; the brief is written in en",
            ),
        ],
    )
    def test_a_rule_measured_on_something_else_is_skipped_with_the_reason(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        binds: Binds,
        edits: dict[str, object],
        reason: str,
    ) -> None:
        rule = make_check_rule(binds=binds)

        # The evaluator breaks when it is called, so a skipped rule shows that it was not.
        result = run_checker([rule], {"plan.uniform": breaks}, edits=edits)

        assert (result.ran, result.skipped) == ((), (Skipped("SHT-011", "plan.uniform", reason),))

    def test_a_rule_measured_on_what_the_brief_uses_runs(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule(binds=Binds(model="seedance-2.5", voice="eleven_v3", language="en"))

        result = run_checker([rule], {"plan.uniform": finds_nothing})

        assert (result.ran, result.skipped) == ((CheckRef("SHT-011", "plan.uniform"),), ())

    def test_a_check_not_built_is_not_built_whatever_it_is_bound_to(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule(binds=Binds(model="other"))], {})

        assert (result.not_built, result.skipped) == ((CheckRef("SHT-011", "plan.uniform"),), ())


class TestChecksThatCannotRun:
    def test_a_check_that_lacks_data_is_skipped_with_what_it_says(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule()], {"plan.uniform": lacks("no voice profile")})

        assert (result.ran, result.findings, result.skipped) == (
            (),
            (),
            (Skipped("SHT-011", "plan.uniform", "no voice profile"),),
        )

    def test_the_other_checks_go_on_after_a_skipped_one(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rules = [make_check_rule("DLG-001", "speech.a"), make_check_rule("SHT-001", "plan.b")]
        evaluators = {"speech.a": lacks("nothing to read"), "plan.b": finds(make_issue())}

        result = run_checker(rules, evaluators)

        assert [finding.rule for finding in result.findings] == ["SHT-001"]

    def test_a_check_that_reads_a_profile_the_brief_lacks_is_skipped_with_the_cause(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        def reads_the_generator(subject: Subject) -> list[Issue]:
            _ = subject.generator
            return []

        result = run_checker(
            [make_check_rule()], {"plan.uniform": reads_the_generator}, base="plain-kitchen"
        )

        assert result.skipped == (
            Skipped("SHT-011", "plan.uniform", "the brief names no generator profile"),
        )

    def test_a_bug_in_a_check_ends_the_run_with_the_check_and_the_rule_named(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        with pytest.raises(CheckError) as refused:
            run_checker([make_check_rule()], {"plan.uniform": breaks})

        assert str(refused.value) == (
            "the check plan.uniform of SHT-011 failed on harbour-morning with RuntimeError: "
            "a bug in the check; this is a bug in the plugin"
        )
        assert isinstance(refused.value.__cause__, RuntimeError)

    def test_a_bug_in_a_check_is_logged_with_its_traceback(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.ERROR, logger="dramakit.check_run"), pytest.raises(CheckError):
            run_checker([make_check_rule()], {"plan.uniform": breaks})

        [record] = caplog.records
        assert (record.getMessage(), record.exc_info is not None) == (
            "the check plan.uniform of SHT-011 failed",
            True,
        )


class TestWhatTheRunHandsTheChecks:
    def test_a_check_reads_the_artifact_the_run_was_given(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_artifact: MakeArtifact
    ) -> None:
        seen: list[Artifact] = []

        def reads(subject: Subject) -> list[Issue]:
            seen.append(read_artifact(subject))
            return []

        artifact = make_artifact()
        run_checker([make_check_rule()], {"plan.uniform": reads}, artifact=artifact)

        assert len(seen) == 1
        assert seen[0] is artifact

    def test_a_check_that_reads_it_is_skipped_when_the_run_gave_none(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        def reads(subject: Subject) -> list[Issue]:
            read_artifact(subject)
            return []

        result = run_checker([make_check_rule()], {"plan.uniform": reads})

        assert result.skipped == (
            Skipped(
                "SHT-011",
                "plan.uniform",
                "the run did not hand the checks what a reviewer reads of the package",
            ),
        )


class TestWaivers:
    def test_a_waiver_on_record_for_the_rule_the_place_and_the_quoted_text_marks_the_finding(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        [finding] = run_checker([make_check_rule()], evaluators).findings

        assert (finding.waiver, finding.standing, finding.severity) == (
            HARBOUR_WAIVER,
            False,
            Severity.WARNING,
        )

    def test_the_spacing_and_case_of_the_quote_do_not_matter(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        quote = "  SHOTS[].planned_s is 4, 4, 4,   4, so no length\nwas chosen for its beat "
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, quote=quote))}

        [finding] = run_checker([make_check_rule()], evaluators).findings

        assert finding.waiver == HARBOUR_WAIVER

    def test_other_quoted_text_leaves_the_finding_standing_and_says_why(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        quote = "shots[].planned_s is 4, 4, 4, 5, so no length was chosen for its beat"
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, quote=quote))}

        result = run_checker([make_check_rule()], evaluators)

        [finding] = result.findings
        assert (finding.waiver, finding.standing, result.notes) == (
            None,
            True,
            (
                "the waiver of 2026-10-24 for SHT-011 at shots was given for other quoted text, "
                "so the finding is open again",
            ),
        )

    def test_a_waiver_for_another_path_leaves_the_finding_standing_without_a_note(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, path="shots[0]"))}

        result = run_checker([make_check_rule()], evaluators)

        [finding] = result.findings
        assert (finding.waiver, finding.standing, result.notes) == (None, True, ())

    def test_a_waiver_for_another_rule_leaves_the_finding_standing(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rule = make_check_rule("SHT-012", "plan.other")

        [finding] = run_checker([rule], {"plan.other": finds(waived_issue(make_issue))}).findings

        assert finding.waiver is None

    def test_a_recorded_finding_without_a_waiver_waives_nothing(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        [finding] = run_checker(
            [make_check_rule()], evaluators, edits={"tail.findings[0].waiver": None}
        ).findings

        assert finding.waiver is None

    def test_a_dismissal_without_a_waiver_waives_nothing(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}
        edits = {"tail.findings[0].waiver": None, "tail.findings[0].status": "contradicted"}

        [finding] = run_checker([make_check_rule()], evaluators, edits=edits).findings

        assert finding.waiver is None

    def test_the_first_waiver_on_record_for_a_key_is_the_one_used(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        second = {
            "rule": "SHT-011",
            "message": "again",
            "path": "shots",
            "quote": HARBOUR_WAIVED_QUOTE,
            "waiver": {"reason": "later", "on": "2026-10-25"},
        }
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        [finding] = run_checker(
            [make_check_rule()],
            evaluators,
            edits={"tail.findings": lambda recorded: [*recorded, second]},
        ).findings

        assert finding.waiver == HARBOUR_WAIVER

    @pytest.mark.parametrize("member", ["quote", "path"])
    def test_a_waiver_that_names_no_place_or_quotes_nothing_is_told_and_covers_no_finding(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        member: str,
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        result = run_checker(
            [make_check_rule()], evaluators, edits={f"tail.findings[0].{member}": None}
        )

        [finding] = result.findings
        assert (finding.waiver, result.notes) == (
            None,
            (
                "the package records a waiver for SHT-011 that names no path or quotes nothing, "
                "so it covers no finding",
            ),
        )

    def test_a_waiver_for_a_rule_that_cannot_be_overridden_is_told_and_not_used(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rule = make_check_rule("TIM-001", "budget.scene_sum", tier=Tier.STRUCTURAL)
        evaluators = {"budget.scene_sum": finds(waived_issue(make_issue))}

        result = run_checker([rule], evaluators, edits={"tail.findings[0].rule": "TIM-001"})

        [finding] = result.findings
        assert (finding.waiver, finding.blocking, result.notes) == (
            None,
            True,
            (
                "the package records a waiver for TIM-001, which cannot be overridden; "
                "its findings stand",
            ),
        )

    @pytest.mark.parametrize("rule_id", ["TIM-001", "ZZZ-999"])
    def test_a_recorded_finding_without_a_waiver_is_told_about_in_no_note(
        self, run_checker: RunChecker, make_check_rule: MakeRule, rule_id: str
    ) -> None:
        rule = make_check_rule("TIM-001", "budget.scene_sum", tier=Tier.STRUCTURAL)
        edits = {"tail.findings[0].rule": rule_id, "tail.findings[0].waiver": None}

        result = run_checker([rule], {}, edits=edits)

        assert result.notes == ()

    def test_a_waiver_for_a_rule_that_is_not_in_the_registry_is_told(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule()], {}, edits={"tail.findings[0].rule": "ZZZ-999"})

        assert result.notes == ("the package records a waiver for ZZZ-999, which is no rule",)

    def test_a_waiver_is_told_about_whether_or_not_its_check_ran(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule("TIM-001", "budget.scene_sum", tier=Tier.STRUCTURAL)

        result = run_checker([rule], {}, edits={"tail.findings[0].rule": "TIM-001"})

        assert len(result.notes) == 1

    @pytest.mark.parametrize("by", [None, "agent"])
    def test_an_error_stands_under_a_waiver_that_is_not_the_users_and_says_why(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        by: str | None,
    ) -> None:
        rule = make_check_rule(tier=Tier.REVIEWED, override=Override.WITH_REASON)
        edits = {} if by is None else {"tail.findings[0].waiver.by": by}

        result = run_checker([rule], {"plan.uniform": finds(waived_issue(make_issue))}, edits=edits)

        [finding] = result.findings
        assert (finding.waiver, finding.blocking, result.notes) == (
            None,
            True,
            (
                "the waiver of 2026-10-24 for SHT-011 at shots is not the user's, and only the "
                "user waives an error, so the finding stands",
            ),
        )

    def test_the_users_waiver_marks_an_error(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rule = make_check_rule(tier=Tier.REVIEWED, override=Override.WITH_REASON)
        edits = {"tail.findings[0].waiver.by": "user"}

        result = run_checker([rule], {"plan.uniform": finds(waived_issue(make_issue))}, edits=edits)

        [finding] = result.findings
        assert (finding.waiver, finding.blocking, result.notes) == (
            Waiver(HARBOUR_WAIVER.reason, HARBOUR_WAIVER.on, WaiverBy.USER),
            False,
            (),
        )

    def test_a_waiver_that_matches_no_finding_is_not_told(
        self, run_checker: RunChecker, make_check_rule: MakeRule
    ) -> None:
        result = run_checker([make_check_rule()], {"plan.uniform": finds_nothing})

        assert result.notes == ()


class TestAWaiverAtAnItemNamedByIdOrByPosition:
    """Live findings name an item by its position; the record names it by its id."""

    @staticmethod
    def waived_at(recorded: str) -> dict[str, object]:
        return {"tail.findings[0].path": recorded}

    @pytest.mark.parametrize(
        ("recorded", "found"),
        [
            pytest.param("shots[s03].planned_s", "shots[2].planned_s", id="id on record"),
            pytest.param("shots[2].planned_s", "shots[s03].planned_s", id="position on record"),
            pytest.param("shots[s03].planned_s", "shots[s03].planned_s", id="id on both sides"),
            pytest.param("shots[2].planned_s", "shots[2].planned_s", id="position on both sides"),
        ],
    )
    def test_the_waiver_covers_the_finding_whichever_way_each_names_the_item(
        self,
        run_checker: RunChecker,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        recorded: str,
        found: str,
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, path=found))}

        [finding] = run_checker(
            [make_check_rule()], evaluators, edits=self.waived_at(recorded)
        ).findings

        assert (finding.waiver, finding.standing) == (HARBOUR_WAIVER, False)

    def test_the_waiver_of_one_item_does_not_cover_another(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, path="shots[3].planned_s"))}

        result = run_checker(
            [make_check_rule()], evaluators, edits=self.waived_at("shots[s03].planned_s")
        )

        [finding] = result.findings
        assert (finding.waiver, finding.standing, result.notes) == (None, True, ())

    def test_other_quoted_text_at_the_item_reopens_the_finding_and_names_the_place_by_id(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = waived_issue(make_issue, path="shots[2].planned_s", quote="shots[].planned_s is 5")

        result = run_checker(
            [make_check_rule()],
            {"plan.uniform": finds(issue)},
            edits=self.waived_at("shots[s03].planned_s"),
        )

        assert result.notes == (
            "the waiver of 2026-10-24 for SHT-011 at shots[2].planned_s was given for other "
            "quoted text, so the finding is open again",
        )

    def test_a_waiver_stays_with_the_item_when_another_is_written_in_front_of_it(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        edits = {
            **self.waived_at("shots[s03].planned_s"),
            "shots": lambda old: [{**old[0], "id": "s00"}, *old],
        }
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, path="shots[3].planned_s"))}

        [finding] = run_checker([make_check_rule()], evaluators, edits=edits).findings

        assert finding.waiver == HARBOUR_WAIVER

    def test_a_waiver_at_an_id_that_names_no_item_covers_nothing_and_breaks_nothing(
        self, run_checker: RunChecker, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue, path="shots[2].planned_s"))}

        result = run_checker(
            [make_check_rule()], evaluators, edits=self.waived_at("shots[s99].planned_s")
        )

        [finding] = result.findings
        assert (finding.waiver, result.notes) == (None, ())


class TestWhatTheEntriesTellAbout:
    def test_a_check_ref_gives_its_group(self) -> None:
        assert CheckRef("DLG-001", "speech.band").as_dict() == {
            "rule": "DLG-001",
            "check": "speech.band",
            "group": "speech",
        }

    def test_a_skipped_check_gives_its_reason(self) -> None:
        assert Skipped("DLG-001", "speech.band", "no voice").as_dict() == {
            "rule": "DLG-001",
            "check": "speech.band",
            "reason": "no voice",
        }
