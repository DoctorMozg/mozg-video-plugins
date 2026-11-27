"""Health reports: levels, exit statuses and the text and JSON a run prints."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest
from dramakit.report import Check, Level, Report

OK = Check("registry loads", Level.OK, "58 rules")
WARN = Check("evidence is fresh", Level.WARN, "3 stale", "re-check the sources")
FAIL = Check("checks exist", Level.FAIL, "SCR-001 names a check that is missing")


class TestCheck:
    def test_the_fix_is_optional(self) -> None:
        assert OK.fix is None
        assert WARN.fix == "re-check the sources"

    def test_detail_and_fix_are_folded_to_one_clean_line(self) -> None:
        check = Check("x", Level.WARN, "first\nsecond\x1b[0m", "do\tthis\nnow")

        assert check.detail == "first second?[0m"
        assert check.fix == "do this now"

    @pytest.mark.parametrize("name", ["", "   ", "\n"])
    def test_a_check_needs_a_name(self, name: str) -> None:
        with pytest.raises(ValueError, match="the name of a check must be a non-empty text"):
            Check(name, Level.OK, "detail")

    def test_a_check_cannot_be_changed(self) -> None:
        with pytest.raises(FrozenInstanceError):
            OK.detail = "other"  # type: ignore[misc]

    def test_the_levels_are_the_words_in_the_output(self) -> None:
        assert [level.value for level in Level] == ["ok", "warn", "fail"]


class TestReportShape:
    @pytest.mark.parametrize("title", ["", "  "])
    def test_a_report_needs_a_title(self, title: str) -> None:
        with pytest.raises(ValueError, match="the title of a report must be a non-empty text"):
            Report(title, ())

    def test_checks_given_as_a_list_are_kept_as_a_tuple(self) -> None:
        checks = [OK, WARN]
        report = Report("rules", checks)  # type: ignore[arg-type]
        checks.append(FAIL)

        assert report.checks == (OK, WARN)

    def test_of_takes_any_iterable_of_checks(self) -> None:
        report = Report.of("rules", (check for check in (OK, FAIL)))

        assert report.checks == (OK, FAIL)

    def test_an_empty_report_is_clean(self) -> None:
        report = Report("rules", ())

        assert (
            report.failed,
            report.warned,
            report.exit_code(),
            report.exit_code(strict=True),
        ) == (
            False,
            False,
            0,
            0,
        )


class TestExitCode:
    @pytest.mark.parametrize(
        ("checks", "strict", "expected"),
        [
            ((OK,), False, 0),
            ((OK,), True, 0),
            ((OK, WARN), False, 0),
            ((OK, WARN), True, 1),
            ((OK, FAIL), False, 1),
            ((OK, FAIL), True, 1),
            ((WARN, FAIL), False, 1),
            ((FAIL,), False, 1),
        ],
        ids=[
            "ok",
            "ok strict",
            "warning",
            "warning strict",
            "failure",
            "failure strict",
            "both",
            "failure alone",
        ],
    )
    def test_failures_fail_and_warnings_fail_only_when_strict(
        self, checks: tuple[Check, ...], strict: bool, expected: int
    ) -> None:
        assert Report("rules", checks).exit_code(strict) == expected

    def test_a_warning_alone_does_not_fail_unless_asked_to(self) -> None:
        assert Report("rules", (WARN,)).exit_code() == 0

    def test_failed_and_warned_look_at_their_own_level_only(self) -> None:
        assert (Report("r", (WARN,)).failed, Report("r", (WARN,)).warned) == (False, True)
        assert (Report("r", (FAIL,)).failed, Report("r", (FAIL,)).warned) == (True, False)


class TestRender:
    def test_each_check_is_one_tagged_line_and_the_summary_closes_the_text(self) -> None:
        text = Report("rules", (OK, FAIL)).render()

        assert text.splitlines() == [
            "[ok  ] registry loads: 58 rules",
            "[FAIL] checks exist: SCR-001 names a check that is missing",
            "rules: 1 ok, 0 warn, 1 fail",
        ]

    def test_a_fix_goes_on_its_own_indented_line_under_its_check(self) -> None:
        text = Report("rules", (WARN, OK)).render()

        assert text.splitlines() == [
            "[warn] evidence is fresh: 3 stale",
            "       fix: re-check the sources",
            "[ok  ] registry loads: 58 rules",
            "rules: 1 ok, 1 warn, 0 fail",
        ]

    def test_an_empty_report_is_only_the_summary(self) -> None:
        assert Report("rules", ()).render() == "rules: 0 ok, 0 warn, 0 fail"

    def test_the_summary_counts_every_level(self) -> None:
        assert Report("rules", (OK, OK, WARN, FAIL, FAIL, FAIL)).summary() == (
            "rules: 2 ok, 1 warn, 3 fail"
        )


class TestJson:
    def test_the_dict_lists_the_checks_in_order_with_their_fix(self) -> None:
        assert Report("rules", (OK, WARN)).as_dict() == {
            "title": "rules",
            "ok": True,
            "checks": [
                {"name": "registry loads", "level": "ok", "detail": "58 rules", "fix": None},
                {
                    "name": "evidence is fresh",
                    "level": "warn",
                    "detail": "3 stale",
                    "fix": "re-check the sources",
                },
            ],
        }

    def test_ok_is_false_when_a_check_failed_and_true_for_warnings(self) -> None:
        assert Report("r", (FAIL,)).as_dict()["ok"] is False
        assert Report("r", (WARN,)).as_dict()["ok"] is True

    def test_the_json_reads_back_to_the_dict_and_is_indented(self) -> None:
        report = Report("rules", (OK, FAIL))
        text = report.as_json()

        assert json.loads(text) == report.as_dict()
        assert text.startswith('{\n  "title": "rules"')

    def test_non_ascii_text_is_escaped_so_any_terminal_shows_it(self) -> None:
        check = Check("caf\N{LATIN SMALL LETTER E WITH ACUTE}", Level.OK, "done")

        assert "\\u00e9" in Report("rules", (check,)).as_json()
