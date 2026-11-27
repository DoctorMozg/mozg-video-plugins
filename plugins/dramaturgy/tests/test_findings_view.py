"""Findings as the lint commands show them: lines, a count, a JSON summary and an exit status."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import Finding, FixKind, Severity, Status, Waiver, WaiverBy
from dramakit.findings_view import (
    exit_status,
    finding_lines,
    findings_text,
    summary_json,
    summary_line,
    waived_json,
)
from dramakit.text import MAX_MESSAGE
from dramakit.view import INDENT

MakeFinding = Callable[..., Finding]

WAIVER = Waiver("the user wants the long shot", "2026-10-24", WaiverBy.USER)
# The field of a finding, the line that shows it and that line with a hole for the text.
FIELD_LINES = [
    ("message", 0, "{path}  warning  {rule}  {text}"),
    ("quote", 1, f"{INDENT}checked: {{text}}"),
    ("suggested_fix", 2, f"{INDENT}fix (creative): {{text}}"),
]
# The same without the quote, which is wrapped and never cut.
CUT_LINES = [row for row in FIELD_LINES if row[0] != "quote"]
CHECKED = f"{INDENT}checked: "
HANGING = " " * len(CHECKED)


def quote_text(lines: list[str]) -> list[str]:
    """The text of each line of a quote, without the label or the indent that opens the line."""
    return [line[len(CHECKED) :] for line in lines]


class TestFindingLines:
    def test_a_finding_is_a_line_then_what_was_checked_and_the_fix(
        self, make_finding: MakeFinding
    ) -> None:
        finding = make_finding()

        assert finding_lines(finding) == [
            f"{finding.path}  warning  {finding.rule}  {finding.message}",
            f"{INDENT}checked: {finding.quote}",
            f"{INDENT}fix (creative): {finding.suggested_fix}",
        ]

    @pytest.mark.parametrize("kind", FixKind)
    def test_the_kind_of_fix_is_shown(self, make_finding: MakeFinding, kind: FixKind) -> None:
        finding = make_finding(fix_kind=kind)

        assert finding_lines(finding)[2] == f"{INDENT}fix ({kind.value}): {finding.suggested_fix}"

    def test_a_fix_without_a_kind_is_shown_without_one(self, make_finding: MakeFinding) -> None:
        finding = make_finding(fix_kind=None)

        assert finding_lines(finding)[2] == f"{INDENT}fix: {finding.suggested_fix}"

    def test_a_finding_without_a_fix_has_two_lines(self, make_finding: MakeFinding) -> None:
        assert len(finding_lines(make_finding(fix_kind=None, suggested_fix=None))) == 2

    def test_a_finding_without_a_place_has_a_dash_for_it(self, make_finding: MakeFinding) -> None:
        finding = make_finding(path=None)

        assert finding_lines(finding)[0].startswith(f"-  warning  {finding.rule}  ")

    def test_a_place_from_a_file_name_is_one_printable_line(
        self, make_finding: MakeFinding
    ) -> None:
        finding = make_finding(path="a\nb\x1b[31m.fountain:3")

        assert finding_lines(finding)[0].startswith(
            f"a b?[31m.fountain:3  warning  {finding.rule}  "
        )

    def test_a_waiver_on_record_is_shown_with_its_day_and_reason(
        self, make_finding: MakeFinding
    ) -> None:
        lines = finding_lines(make_finding(waiver=WAIVER))

        assert lines[-1] == f"{INDENT}waived on 2026-10-24: the user wants the long shot"

    def test_a_waiver_that_is_not_the_users_says_whose_it_is(
        self, make_finding: MakeFinding
    ) -> None:
        lines = finding_lines(make_finding(waiver=Waiver("short enough", "2026-10-24")))

        assert lines[-1] == f"{INDENT}waived on 2026-10-24 by the agent: short enough"

    def test_the_reason_of_a_waiver_is_one_printable_line(self, make_finding: MakeFinding) -> None:
        waiver = Waiver("first\nsecond\x1b[31m third", "2026-10-24", WaiverBy.USER)

        lines = finding_lines(make_finding(waiver=waiver))

        assert lines[-1] == f"{INDENT}waived on 2026-10-24: first second?[31m third"

    def test_a_long_reason_of_a_waiver_is_cut_with_three_dots(
        self, make_finding: MakeFinding
    ) -> None:
        lines = finding_lines(make_finding(waiver=Waiver("x" * 1000, "2026-10-24", WaiverBy.USER)))

        assert lines[-1] == f"{INDENT}waived on 2026-10-24: " + "x" * (MAX_MESSAGE - 3) + "..."

    def test_a_finding_without_a_waiver_has_no_waiver_line(self, make_finding: MakeFinding) -> None:
        assert not any("waived" in line for line in finding_lines(make_finding()))

    @pytest.mark.parametrize("severity", Severity)
    def test_the_severity_is_shown_as_stored(
        self, make_finding: MakeFinding, severity: Severity
    ) -> None:
        assert f"  {severity.value}  " in finding_lines(make_finding(severity))[0]

    @pytest.mark.parametrize(("field", "index", "template"), FIELD_LINES)
    def test_text_from_a_file_is_one_printable_line(
        self, make_finding: MakeFinding, field: str, index: int, template: str
    ) -> None:
        finding = make_finding(**{field: "first\nsecond\x1b[31m third"})

        assert finding_lines(finding)[index] == template.format(
            path=finding.path, rule=finding.rule, text="first second?[31m third"
        )

    @pytest.mark.parametrize(("field", "index", "template"), CUT_LINES)
    def test_a_long_text_is_cut_with_three_dots(
        self, make_finding: MakeFinding, field: str, index: int, template: str
    ) -> None:
        finding = make_finding(**{field: "x" * 1000})

        assert finding_lines(finding)[index] == template.format(
            path=finding.path, rule=finding.rule, text="x" * (MAX_MESSAGE - 3) + "..."
        )


class TestCheckedQuote:
    @pytest.mark.parametrize("size", [1, 100, MAX_MESSAGE])
    def test_a_quote_that_fits_the_width_stays_on_one_line(
        self, make_finding: MakeFinding, size: int
    ) -> None:
        lines = finding_lines(make_finding(quote="x" * size, suggested_fix=None))

        assert lines[1:] == [f"{CHECKED}{'x' * size}"]

    @pytest.mark.parametrize("size", [265, 369, 1000])
    def test_a_longer_quote_is_shown_whole_in_lines_that_hang_under_its_text(
        self, make_finding: MakeFinding, size: int
    ) -> None:
        # CHR-002 quotes reach 265 characters, SHT-022 quotes 369.
        quote = " ".join(f"word{number:03d}" for number in range(size // 8))
        lines = finding_lines(make_finding(quote=quote, suggested_fix=None))[1:]

        assert (
            " ".join(quote_text(lines)) == quote,
            lines[0].startswith(CHECKED),
            all(line.startswith(HANGING) for line in lines[1:]),
            max(len(text) for text in quote_text(lines)) <= MAX_MESSAGE,
        ) == (True, True, True, True)

    def test_a_quote_just_over_the_width_goes_on_in_a_second_line(
        self, make_finding: MakeFinding
    ) -> None:
        quote = "x" * (MAX_MESSAGE - 1) + " y"

        lines = finding_lines(make_finding(quote=quote, suggested_fix=None))

        assert lines[1:] == [f"{CHECKED}{'x' * (MAX_MESSAGE - 1)}", f"{HANGING}y"]

    def test_a_word_longer_than_the_width_is_split_and_nothing_is_lost(
        self, make_finding: MakeFinding
    ) -> None:
        lines = finding_lines(make_finding(quote="x" * 1000, suggested_fix=None))[1:]

        assert ["".join(quote_text(lines)), len(lines)] == ["x" * 1000, 5]

    def test_a_hyphenated_word_is_moved_whole_not_broken_at_its_hyphen(
        self, make_finding: MakeFinding
    ) -> None:
        quote = "a" * (MAX_MESSAGE - 3) + " close-up"

        lines = finding_lines(make_finding(quote=quote, suggested_fix=None))

        assert lines[2] == f"{HANGING}close-up"

    def test_the_fix_and_the_waiver_come_after_the_last_line_of_the_quote(
        self, make_finding: MakeFinding
    ) -> None:
        finding = make_finding(quote="word " * 100, waiver=WAIVER)

        lines = finding_lines(finding)

        assert [line.split(":")[0].strip() for line in lines[-2:]] == [
            "fix (creative)",
            "waived on 2026-10-24",
        ]
        assert lines[0].startswith(f"{finding.path}  warning")

    def test_text_from_a_file_in_a_long_quote_is_printable_on_every_line(
        self, make_finding: MakeFinding
    ) -> None:
        quote = "first\nsecond\x1b[31m " + "word " * 100

        lines = finding_lines(make_finding(quote=quote, suggested_fix=None))[1:]

        assert (len(lines) > 1, any("\n" in line or "\x1b" in line for line in lines)) == (
            True,
            False,
        )
        assert lines[0].startswith(f"{CHECKED}first second?[31m word")


class TestSummaryLine:
    @pytest.mark.parametrize(
        ("severities", "text"),
        [
            ([], "no findings"),
            ([Severity.ERROR], "1 finding: 1 error, 0 warnings, 0 info"),
            ([Severity.WARNING], "1 finding: 0 errors, 1 warning, 0 info"),
            ([Severity.INFO], "1 finding: 0 errors, 0 warnings, 1 info"),
            ([Severity.INFO] * 3, "3 findings: 0 errors, 0 warnings, 3 info"),
            (
                [Severity.ERROR, Severity.WARNING, Severity.WARNING, Severity.INFO],
                "4 findings: 1 error, 2 warnings, 1 info",
            ),
        ],
    )
    def test_the_findings_are_counted_by_severity(
        self, make_finding: MakeFinding, severities: list[Severity], text: str
    ) -> None:
        assert summary_line([make_finding(severity) for severity in severities]) == text

    def test_the_findings_with_a_waiver_are_counted_as_waived(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(waiver=WAIVER), make_finding(), make_finding(waiver=WAIVER)]

        assert summary_line(findings) == "3 findings: 0 errors, 3 warnings, 0 info (2 waived)"


class TestFindingsText:
    def test_every_finding_then_the_count(self, make_finding: MakeFinding) -> None:
        findings = [make_finding(), make_finding(Severity.ERROR, path="pier.fountain:9")]

        assert findings_text(findings).splitlines() == [
            *finding_lines(findings[0]),
            *finding_lines(findings[1]),
            "2 findings: 1 error, 1 warning, 0 info",
        ]

    def test_no_finding_is_said_in_one_line(self) -> None:
        assert findings_text([]) == "no findings"


class TestSummaryJson:
    def test_the_counts_by_severity_and_the_findings_that_block(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [
            make_finding(Severity.ERROR),
            make_finding(Severity.ERROR, waiver=WAIVER),
            make_finding(Severity.ERROR, status=Status.CONTRADICTED),
            make_finding(Severity.WARNING),
            make_finding(Severity.WARNING),
            make_finding(Severity.INFO),
        ]

        assert summary_json(findings) == {"errors": 3, "warnings": 2, "info": 1, "blocking": 1}

    def test_no_finding_is_four_zeros(self) -> None:
        assert summary_json([]) == {"errors": 0, "warnings": 0, "info": 0, "blocking": 0}


class TestWaivedJson:
    def test_each_waived_finding_gives_its_rule_its_place_the_waiver_and_who_gave_it(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [
            make_finding(rule="SHT-011", path="shots", waiver=WAIVER),
            make_finding(rule="SHT-012", path="shots[0]"),
            make_finding(rule="TIM-009", path="script.words", waiver=Waiver("short", "2026-10-25")),
        ]

        assert waived_json(findings) == [
            {
                "rule": "SHT-011",
                "path": "shots",
                "reason": "the user wants the long shot",
                "on": "2026-10-24",
                "by": "user",
            },
            {
                "rule": "TIM-009",
                "path": "script.words",
                "reason": "short",
                "on": "2026-10-25",
                "by": "agent",
            },
        ]

    def test_findings_without_a_waiver_list_nothing(self, make_finding: MakeFinding) -> None:
        assert waived_json([make_finding(), make_finding(status=Status.CONTRADICTED)]) == []

    def test_no_finding_lists_nothing(self) -> None:
        assert waived_json([]) == []


class TestExitStatus:
    @pytest.mark.parametrize(
        ("severity", "strict", "status"),
        [
            (Severity.ERROR, False, EXIT_FAILED),
            (Severity.ERROR, True, EXIT_FAILED),
            (Severity.WARNING, False, EXIT_OK),
            (Severity.WARNING, True, EXIT_FAILED),
            (Severity.INFO, False, EXIT_OK),
            (Severity.INFO, True, EXIT_OK),
        ],
    )
    def test_an_error_fails_and_a_warning_fails_only_when_strict(
        self, make_finding: MakeFinding, severity: Severity, strict: bool, status: int
    ) -> None:
        assert exit_status([make_finding(severity)], strict) == status

    def test_an_error_on_record_as_waived_does_not_fail(self, make_finding: MakeFinding) -> None:
        assert exit_status([make_finding(Severity.ERROR, waiver=WAIVER)], strict=True) == EXIT_OK

    def test_an_error_shown_to_be_false_does_not_fail(self, make_finding: MakeFinding) -> None:
        contradicted = make_finding(Severity.ERROR, status=Status.CONTRADICTED)

        assert exit_status([contradicted]) == EXIT_OK

    def test_a_warning_waived_on_record_does_not_fail_even_when_strict(
        self, make_finding: MakeFinding
    ) -> None:
        assert exit_status([make_finding(Severity.WARNING, waiver=WAIVER)], strict=True) == EXIT_OK

    def test_a_warning_shown_to_be_false_does_not_fail_even_when_strict(
        self, make_finding: MakeFinding
    ) -> None:
        contradicted = make_finding(Severity.WARNING, status=Status.CONTRADICTED)

        assert exit_status([contradicted], strict=True) == EXIT_OK

    def test_a_standing_warning_next_to_a_waived_one_still_fails_when_strict(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(Severity.WARNING, waiver=WAIVER), make_finding(Severity.WARNING)]

        assert exit_status(findings, strict=True) == EXIT_FAILED

    def test_one_blocking_finding_among_mild_ones_fails(self, make_finding: MakeFinding) -> None:
        findings = [make_finding(Severity.INFO), make_finding(Severity.ERROR), make_finding()]

        assert exit_status(findings) == EXIT_FAILED

    @pytest.mark.parametrize("strict", [False, True])
    def test_no_finding_does_not_fail(self, strict: bool) -> None:
        assert exit_status([], strict) == EXIT_OK
