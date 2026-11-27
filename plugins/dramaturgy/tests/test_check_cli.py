"""The `check` command: what it prints, what it exits with and what ends it before it checks."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_docs import breaks, finds, finds_nothing, lacks, waived_issue
from dramakit.app import main
from dramakit.check_cli import read_package_script
from dramakit.check_fountain import EVALUATORS as FOUNTAIN_EVALUATORS
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Binds
from dramakit.findings import Issue
from dramakit.package import Package
from dramakit.rules import Rule, RuleRegistry, Tier
from dramakit.rules_loader import RegistrySource
from dramakit.sources import Sources
from dramakit.subject import Evaluator
from dramakit.view import INDENT

MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeIssue = Callable[..., Issue]
MakeSources = Callable[..., Sources]
MakePackage = Callable[..., Package]
WritePackage = Callable[..., Path]
Run = Callable[..., tuple[int, str, str]]
RunCheck = Callable[..., tuple[int, str, str]]

# The waiver harbour-morning records for the finding of SHT-011 at `shots`, as a report shows it.
WAIVER = {
    "reason": "A 16 second piece at the 4 second floor holds four shots, and no beat needs more "
    "than one.",
    "on": "2026-10-24",
}

REPORT_KEYS = [
    "source",
    "package_id",
    "findings",
    "summary",
    "waived",
    "ran",
    "not_built",
    "skipped",
    "notes",
]


@pytest.fixture
def run_check(
    run_dramakit: Run, make_registry: MakeRegistry, write_package: WritePackage
) -> RunCheck:
    """Runs `dramakit check` on the example package with rules and evaluators of the test."""

    def run(
        rules: Sequence[Rule],
        evaluators: Mapping[str, Evaluator],
        *argv: str,
        edits: Mapping[str, object] | None = None,
        base: str = "plain",
        script: str | None = None,
    ) -> tuple[int, str, str]:
        registry = make_registry(rules=tuple(sorted(rules, key=lambda rule: rule.id)))
        path = write_package(edits, base=base, script=script)
        return run_dramakit("check", str(path), *argv, load=lambda: registry, evaluators=evaluators)

    return run


class TestText:
    def test_a_package_without_findings_is_said_in_a_line_then_the_checks_are_counted(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        status, out, err = run_check([make_check_rule()], {"plan.uniform": finds_nothing})

        assert (status, out.splitlines(), err) == (EXIT_OK, ["no findings", "checks: 1 ran"], "")

    def test_the_report_ends_with_one_line_break_so_the_prompt_starts_on_its_own_line(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds_nothing})

        assert out.endswith("checks: 1 ran\n")

    def test_a_finding_is_shown_with_its_place_what_was_checked_and_the_fix(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = make_issue(path="shots[1]")

        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds(issue)})

        assert out.splitlines()[:4] == [
            f"shots[1]  warning  SHT-011  {issue.message}",
            f"{INDENT}checked: {issue.quote}",
            f"{INDENT}fix (creative): {issue.suggested_fix}",
            "1 finding: 0 errors, 1 warning, 0 info",
        ]

    def test_a_finding_with_a_waiver_on_record_shows_it_and_is_counted_as_waived(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = waived_issue(make_issue, suggested_fix=None, fix_kind=None)

        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds(issue)})

        assert out.splitlines()[:4] == [
            f"shots  warning  SHT-011  {issue.message}",
            f"{INDENT}checked: {issue.quote}",
            f"{INDENT}waived on 2026-10-24 by the agent: A 16 second piece at the 4 second floor "
            "holds four shots, and no beat needs more than one.",
            "1 finding: 0 errors, 1 warning, 0 info (1 waived)",
        ]

    def test_the_checks_not_built_are_counted_by_group_and_the_json_is_offered(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rules = [
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("DLG-002", "speech.b"),
            make_check_rule("SHT-001", "plan.c"),
            make_check_rule("TIM-001", "budget.d"),
        ]

        _, out, _ = run_check(rules, {"budget.d": finds_nothing}, base="plain-kitchen")

        assert out.splitlines()[-1] == (
            "checks: 1 ran, 3 not built yet (plan 1, speech 2); --json lists them"
        )

    def test_a_skipped_check_is_listed_with_its_reason(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rules = [make_check_rule("DLG-001", "speech.a"), make_check_rule("SHT-001", "plan.b")]
        evaluators = {
            "speech.a": lacks("the brief names no voice profile"),
            "plan.b": finds_nothing,
        }

        _, out, _ = run_check(rules, evaluators, base="plain-kitchen")

        assert out.splitlines()[1:] == [
            "checks: 1 ran, 1 skipped; --json lists them",
            "skipped DLG-001 speech.a: the brief names no voice profile",
        ]

    def test_a_rule_measured_on_another_model_is_skipped_with_what_it_is_bound_to(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule(binds=Binds(model="other"))

        _, out, _ = run_check([rule], {"plan.uniform": breaks})

        assert out.splitlines()[-1] == (
            "skipped SHT-011 plan.uniform: bound to the generator profile other; "
            "the brief uses seedance-2.5"
        )

    def test_a_note_about_the_waivers_of_the_package_comes_last(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        _, out, _ = run_check([make_check_rule()], {}, edits={"tail.findings[0].rule": "ZZZ-999"})

        assert out.splitlines()[-1] == (
            "note: the package records a waiver for ZZZ-999, which is no rule"
        )

    def test_a_finding_of_the_script_is_placed_by_the_name_of_its_file(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule("SCR-003", "fountain.inner_states")

        _, out, _ = run_check(
            [rule], FOUNTAIN_EVALUATORS, script="INT. PIER - DAY\n\nMara feels sad.\n"
        )

        assert out.startswith("harbour-morning.fountain:3  warning  SCR-003  ")


class TestJson:
    def test_the_report_has_the_keys_and_the_package_it_is_about(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds_nothing}, "--json")

        report = json.loads(out)
        assert (list(report), report["source"], report["package_id"]) == (
            REPORT_KEYS,
            "harbour-morning.json",
            "harbour-morning",
        )

    def test_the_report_is_indented_for_a_person_and_ends_with_one_line_break(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds_nothing}, "--json")

        assert out.splitlines()[:2] == ["{", '  "source": "harbour-morning.json",']
        assert out.endswith("}\n")

    def test_a_finding_is_in_the_shape_the_package_stores(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = make_issue(path="shots[1]")

        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds(issue)}, "--json")

        assert json.loads(out)["findings"] == [
            {
                "rule": "SHT-011",
                "tier": "craft_default",
                "severity": "warning",
                "message": issue.message,
                "quote": issue.quote,
                "status": "verified",
                "skill": "drama-shots",
                "path": "shots[1]",
                "fix_kind": "creative",
                "suggested_fix": issue.suggested_fix,
            }
        ]

    def test_the_summary_counts_the_findings_that_block(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rules = [
            make_check_rule("TIM-001", "budget.a", tier=Tier.STRUCTURAL),
            make_check_rule("SHT-011", "plan.b"),
        ]
        evaluators = {"budget.a": finds(make_issue()), "plan.b": finds(waived_issue(make_issue))}

        _, out, _ = run_check(rules, evaluators, "--json")

        assert json.loads(out)["summary"] == {"errors": 1, "warnings": 1, "info": 0, "blocking": 1}

    def test_a_waiver_is_part_of_the_finding(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        _, out, _ = run_check([make_check_rule()], evaluators, "--json")

        [finding] = json.loads(out)["findings"]
        assert finding["waiver"] == WAIVER

    def test_the_findings_a_waiver_covers_are_listed_as_waived(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        rules = [make_check_rule(), make_check_rule("SHT-012", "plan.other")]
        evaluators = {
            "plan.uniform": finds(waived_issue(make_issue)),
            "plan.other": finds(make_issue(path="shots[0]")),
        }

        _, out, _ = run_check(rules, evaluators, "--json")

        assert json.loads(out)["waived"] == [
            {"rule": "SHT-011", "path": "shots", **WAIVER, "by": "agent"}
        ]

    def test_nothing_is_waived_when_no_waiver_covers_a_finding(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(make_issue(path="shots[0]"))}

        _, out, _ = run_check([make_check_rule()], evaluators, "--json")

        assert json.loads(out)["waived"] == []

    def test_a_waiver_given_for_other_quoted_text_is_told_in_a_note_and_the_finding_stands(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = waived_issue(make_issue, quote="shots[].planned_s is 5, 5, 3, 3, so no length")

        status, out, _ = run_check([make_check_rule()], {"plan.uniform": finds(issue)}, "--json")

        report = json.loads(out)
        assert (status, report["waived"], report["notes"]) == (
            EXIT_OK,
            [],
            [
                "the waiver of 2026-10-24 for SHT-011 at shots was given for other quoted text, "
                "so the finding is open again"
            ],
        )

    def test_the_text_says_so_in_a_note_line(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        issue = waived_issue(make_issue, quote="shots[].planned_s is 5, 5, 3, 3, so no length")

        _, out, _ = run_check([make_check_rule()], {"plan.uniform": finds(issue)})

        assert out.splitlines()[-1] == (
            "note: the waiver of 2026-10-24 for SHT-011 at shots was given for other quoted "
            "text, so the finding is open again"
        )

    def test_the_checks_are_listed_by_what_became_of_them(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rules = [
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("DLG-002", "speech.b"),
            make_check_rule("SHT-001", "plan.c"),
        ]
        evaluators = {"speech.a": lacks("no data"), "plan.c": finds_nothing}

        _, out, _ = run_check(rules, evaluators, "--json")

        report = json.loads(out)
        assert (report["ran"], report["not_built"], report["skipped"]) == (
            [{"rule": "SHT-001", "check": "plan.c", "group": "plan"}],
            [{"rule": "DLG-002", "check": "speech.b", "group": "speech"}],
            [{"rule": "DLG-001", "check": "speech.a", "reason": "no data"}],
        )

    def test_the_notes_are_listed(self, run_check: RunCheck, make_check_rule: MakeRule) -> None:
        _, out, _ = run_check(
            [make_check_rule()], {}, "--json", edits={"tail.findings[0].rule": "ZZZ-999"}
        )

        assert json.loads(out)["notes"] == [
            "the package records a waiver for ZZZ-999, which is no rule"
        ]


class TestReadPackageScript:
    def test_the_error_that_stopped_the_read_is_kept_as_the_cause_of_the_refusal(
        self, make_package: MakePackage, tmp_path: Path
    ) -> None:
        with pytest.raises(DramaError) as refused:
            read_package_script(tmp_path / "harbour-morning.json", make_package())

        cause = refused.value.__cause__
        assert isinstance(cause, FileNotFoundError)
        assert str(refused.value) == f"cannot read the script of harbour-morning: {cause}"


class TestExitStatus:
    @pytest.mark.parametrize(
        ("tier", "argv", "status"),
        [
            (Tier.STRUCTURAL, (), EXIT_FAILED),
            (Tier.STRUCTURAL, ("--strict",), EXIT_FAILED),
            (Tier.CRAFT, (), EXIT_OK),
            (Tier.CRAFT, ("--strict",), EXIT_FAILED),
            (Tier.TASTE, ("--strict",), EXIT_OK),
        ],
    )
    def test_an_error_fails_and_a_warning_fails_only_when_strict(
        self,
        run_check: RunCheck,
        make_check_rule: MakeRule,
        make_issue: MakeIssue,
        tier: Tier,
        argv: tuple[str, ...],
        status: int,
    ) -> None:
        rule = make_check_rule(tier=tier)

        found, _, _ = run_check([rule], {"plan.uniform": finds(make_issue(path="shots[0]"))}, *argv)

        assert found == status

    def test_a_warning_with_a_waiver_on_record_does_not_fail_even_when_strict(
        self, run_check: RunCheck, make_check_rule: MakeRule, make_issue: MakeIssue
    ) -> None:
        evaluators = {"plan.uniform": finds(waived_issue(make_issue))}

        status, _, _ = run_check([make_check_rule()], evaluators, "--strict")

        assert status == EXIT_OK

    def test_checks_that_are_skipped_or_not_built_do_not_fail_the_package(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rules = [make_check_rule("DLG-001", "speech.a"), make_check_rule("SHT-001", "plan.b")]

        status, _, _ = run_check(rules, {"speech.a": lacks("no data")}, "--strict")

        assert status == EXIT_OK


class TestGroups:
    @pytest.fixture
    def rules(self, make_check_rule: MakeRule) -> list[Rule]:
        return [
            make_check_rule("DLG-001", "speech.a"),
            make_check_rule("SHT-001", "plan.b"),
            make_check_rule("TIM-001", "budget.c"),
        ]

    @pytest.mark.parametrize(
        ("argv", "ran"),
        [
            (("--group", "plan"), ["plan.b"]),
            (("--group", "plan", "--group", "budget"), ["plan.b", "budget.c"]),
            ((), ["speech.a", "plan.b", "budget.c"]),
        ],
    )
    def test_only_the_groups_named_are_run(
        self, run_check: RunCheck, rules: list[Rule], argv: tuple[str, ...], ran: list[str]
    ) -> None:
        evaluators = {"speech.a": finds_nothing, "plan.b": finds_nothing, "budget.c": finds_nothing}

        _, out, _ = run_check(rules, evaluators, "--json", *argv)

        assert [ref["check"] for ref in json.loads(out)["ran"]] == ran

    def test_a_group_no_rule_declares_ends_the_run_with_the_groups_there_are(
        self, run_check: RunCheck, rules: list[Rule]
    ) -> None:
        status, out, err = run_check(rules, {}, "--group", "nope")

        assert (status, out, err) == (
            EXIT_USAGE,
            "",
            "dramakit: unknown check group 'nope'; choose from ['budget', 'plan', 'speech']\n",
        )


class TestRefusals:
    def test_a_package_file_that_is_not_there_ends_the_run(
        self, run_dramakit: Run, tmp_path: Path
    ) -> None:
        status, out, err = run_dramakit("check", str(tmp_path / "missing.json"))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: the package file not found: ")

    def test_a_file_that_is_not_json_ends_the_run(self, run_dramakit: Run, tmp_path: Path) -> None:
        path = tmp_path / "package.json"
        path.write_text("{not json", encoding="utf-8")

        status, out, err = run_dramakit("check", str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: ")

    def test_a_package_that_does_not_fit_the_contract_ends_the_run_with_the_field(
        self, run_dramakit: Run, write_package: WritePackage
    ) -> None:
        path = write_package({"brief.mode": "sideways"})

        status, out, err = run_dramakit("check", str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert "brief.mode" in err

    def test_a_brief_with_a_family_the_plugin_does_not_know_ends_the_run(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        status, out, err = run_check([make_check_rule()], {}, edits={"brief.family": "documentary"})

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith(
            "dramakit: the brief of harbour-morning names the family 'documentary'"
        )

    def test_a_script_that_is_not_there_ends_the_run_naming_the_package(
        self, run_dramakit: Run, write_package: WritePackage
    ) -> None:
        path = write_package()
        (path.parent / "harbour-morning.fountain").unlink()

        status, out, err = run_dramakit("check", str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: cannot read the script of harbour-morning: ")

    def test_a_script_that_is_not_utf8_ends_the_run_naming_the_package(
        self, run_dramakit: Run, write_package: WritePackage
    ) -> None:
        path = write_package()
        (path.parent / "harbour-morning.fountain").write_bytes(b"INT. PIER \xff\xfe")

        status, _, err = run_dramakit("check", str(path))

        assert status == EXIT_USAGE
        assert err.startswith("dramakit: cannot read the script of harbour-morning: ")
        assert "is not UTF-8 text" in err

    @pytest.mark.parametrize(
        "name", ["../harbour-morning.fountain", "/etc/hostname", "a/../b.fountain"]
    )
    def test_a_script_outside_the_folder_of_the_package_is_not_read(
        self, run_dramakit: Run, write_package: WritePackage, name: str
    ) -> None:
        path = write_package({"script.file": name}, script="never read")

        status, out, err = run_dramakit("check", str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: the script of harbour-morning is named {name!r}, which is not a path "
            "below the folder of the package file\n"
        )

    def test_a_script_in_a_folder_below_the_package_is_read(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        rule = make_check_rule("SCR-003", "fountain.inner_states")

        status, out, _ = run_check(
            [rule],
            FOUNTAIN_EVALUATORS,
            edits={"script.file": "scripts/pier.fountain"},
            script="INT. PIER - DAY\n\nMara feels sad.\n",
        )

        assert status == EXIT_OK
        assert out.startswith("pier.fountain:3  warning  SCR-003  ")

    def test_a_registry_that_does_not_load_ends_the_run(
        self,
        run_dramakit: Run,
        write_package: WritePackage,
        broken_load: RegistrySource,
    ) -> None:
        status, out, err = run_dramakit("check", str(write_package()), load=broken_load)

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: the rules registry is broken")

    def test_a_data_file_that_does_not_load_ends_the_run(
        self, run_dramakit: Run, write_package: WritePackage, make_sources: MakeSources
    ) -> None:
        def broken_families(pack: object) -> None:
            raise DataFileError("the families file is broken: no templates")

        sources = make_sources(families=broken_families)

        status, out, err = run_dramakit("check", str(write_package()), sources=sources)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the families file is broken: no templates\n"

    def test_a_bug_in_a_check_ends_the_run_and_does_not_look_like_a_failed_package(
        self, run_check: RunCheck, make_check_rule: MakeRule
    ) -> None:
        status, out, err = run_check([make_check_rule()], {"plan.uniform": breaks})

        assert (status, out) == (EXIT_USAGE, "")
        assert "dramakit: the check plan.uniform of SHT-011 failed on harbour-morning" in err


class TestHelp:
    def test_the_files_option_says_it_hashes_the_files_the_provenance_lists(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["check", "--help"], io.StringIO(), io.StringIO())

        shown = " ".join(capsys.readouterr().out.split())
        assert (stop.value.code, "hash the files its provenance lists" in shown) == (EXIT_OK, True)
