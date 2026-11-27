"""The two package examples of the contract against every check the code has."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.check_registry import EVALUATORS
from dramakit.cli import EXIT_OK
from dramakit.rules import Mode, RuleQuery, RuleRegistry

Json = dict[str, Any]
CheckPackage = Callable[..., tuple[int, Json, str]]

BASES = ["harbour", "kitchen"]
MODES = {"harbour": Mode.GENERATED, "kitchen": Mode.FOOTAGE}


def listed(report: Json, *keys: str) -> list[str]:
    return [entry["rule"] for key in keys for entry in report[key]]


class TestTheExamplesPassEveryBuiltCheck:
    @pytest.mark.parametrize("base", BASES)
    def test_an_example_is_checked_without_a_blocking_finding(
        self, check_package: CheckPackage, base: str
    ) -> None:
        status, report, err = check_package(base=base)

        assert (status, report["summary"]["blocking"], err) == (EXIT_OK, 0, "")

    @pytest.mark.parametrize("base", BASES)
    def test_no_error_stands_against_an_example_whatever_the_group(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        standing_errors = [
            finding["rule"]
            for finding in report["findings"]
            if finding["severity"] == "error" and "waiver" not in finding
        ]
        assert standing_errors == []

    @pytest.mark.parametrize("base", BASES)
    def test_the_script_is_read_and_the_fountain_checks_of_the_mode_run(
        self, check_package: CheckPackage, shipped_registry: RuleRegistry, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        in_scope = shipped_registry.select(RuleQuery(family="social", mode=MODES[base]))
        expected = {rule.check for rule in in_scope if rule.check.startswith("fountain.")}
        ran = {entry["check"] for entry in report["ran"] if entry["group"] == "fountain"}
        assert ran == expected

    @pytest.mark.parametrize("base", BASES)
    def test_the_report_is_named_after_the_package_file(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        assert report["source"] == f"{report['package_id']}.json"


class TestEveryRuleOfTheBriefIsAccountedFor:
    @pytest.mark.parametrize("base", BASES)
    def test_each_rule_a_script_decides_is_run_skipped_or_not_built(
        self, check_package: CheckPackage, shipped_registry: RuleRegistry, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        query = RuleQuery(family="social", mode=MODES[base], series=False)
        in_scope = shipped_registry.select(query)
        expected = sorted(rule.id for rule in in_scope if rule.runnable)
        assert sorted(listed(report, "ran", "skipped", "not_built")) == expected

    @pytest.mark.parametrize("base", BASES)
    def test_a_check_is_not_built_exactly_when_the_code_has_no_function_for_it(
        self, check_package: CheckPackage, base: str
    ) -> None:
        _, report, _ = check_package(base=base)

        absent = {entry["check"] for entry in report["not_built"]}
        present = {entry["check"] for key in ("ran", "skipped") for entry in report[key]}
        assert (absent & set(EVALUATORS), present - set(EVALUATORS)) == (set(), set())

    @pytest.mark.parametrize(
        "group", ["fountain", "speech", "budget", "vocab", "plan", "ledger", "footage", "package"]
    )
    def test_a_group_can_be_asked_for_alone(self, check_package: CheckPackage, group: str) -> None:
        status, report, _ = check_package(argv=["--group", group])

        groups = {entry["group"] for key in ("ran", "not_built") for entry in report[key]}
        assert (status, groups <= {group}) == (EXIT_OK, True)


class TestTheWaiverOfHarbour:
    def test_the_finding_the_example_records_a_waiver_for_is_listed_as_waived(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(base="harbour")

        assert [(each["rule"], each["path"], each["on"]) for each in report["waived"]] == [
            ("SHT-011", "shots", "2026-10-24"),
            ("TIM-020", "shots[1].planned_s", "2026-11-07"),
        ]

    def test_an_example_with_no_waiver_lists_none(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="plain-kitchen")

        assert report["waived"] == []

    def test_the_waiver_lapses_when_the_planned_lengths_it_was_given_for_change(
        self, check_package: CheckPackage
    ) -> None:
        longer = {f"shots[{index}].planned_s": 5 for index in range(4)}

        _, report, _ = check_package(longer)

        found = [each for each in report["findings"] if each["rule"] == "SHT-011"]
        assert [(each["quote"], "waiver" in each) for each in found] == [
            ("shots[].planned_s is 5, 5, 5, 5, so no length was chosen for its beat", False)
        ]
        assert (report["waived"], report["notes"]) == (
            [],
            [
                "the waiver of 2026-10-24 for SHT-011 at shots was given for other quoted text, "
                "so the finding is open again",
                "the waiver of 2026-11-07 for TIM-020 at shots[1].planned_s was given for other "
                "quoted text, so the finding is open again",
            ],
        )
