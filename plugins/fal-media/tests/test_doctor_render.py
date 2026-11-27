"""The report of the doctor: a line for each check, a verdict, and the same as one JSON document."""

from __future__ import annotations

import json

import pytest
from fal_cmd_docs import objects_at
from falkit.doctor_finding import Finding, fail, ok, warn
from falkit.doctor_render import counts_of, line_of, report_document, report_text, worst_of

OK = ok("python", "Python 3.12.3")
WARN = warn("key", "FAL_KEY is set", "unset FAL_KEY")
FAIL = fail("ffprobe", "ffprobe is not installed", "install FFmpeg")


def lines_of(text: str) -> list[str]:
    """The check lines of a report: those between the title and the verdict."""
    return text.splitlines()[2:-2]


class TestOneLine:
    def test_an_ok_line_has_the_status_the_name_and_the_detail(self) -> None:
        assert line_of(OK, 7) == "ok    python   Python 3.12.3"

    def test_a_warning_and_a_failure_end_with_their_fix(self) -> None:
        assert line_of(WARN, 7) == "warn  key      FAL_KEY is set  Fix: unset FAL_KEY"
        assert line_of(FAIL, 7) == "fail  ffprobe  ffprobe is not installed  Fix: install FFmpeg"

    def test_the_details_start_in_one_column_for_every_status(self) -> None:
        columns = {line_of(found, 9).index(found.detail) for found in (OK, WARN, FAIL)}

        assert columns == {len("fail  ") + 9 + 2}

    @pytest.mark.parametrize(
        "text",
        ["two\nlines", "tab\there", "escape \x1b[31mred", "carriage\rreturn", "  spaced  out "],
    )
    def test_whatever_a_check_wrote_stays_on_one_line_without_control_characters(
        self, text: str
    ) -> None:
        line = line_of(warn("x", text, text), 3)

        assert "\n" not in line
        assert all(char.isprintable() for char in line)


class TestTheReport:
    def test_it_has_a_title_the_lines_in_order_and_a_verdict(self) -> None:
        text = report_text([OK, WARN, FAIL])

        assert text.splitlines()[0] == "falkit doctor"
        assert lines_of(text) == [line_of(found, 7) for found in (OK, WARN, FAIL)]
        assert text.endswith("\n")

    def test_the_verdict_counts_each_status(self) -> None:
        text = report_text([OK, OK, WARN, FAIL])

        assert text.splitlines()[-1].startswith("4 checks: 2 ok, 1 warn, 1 fail.")

    def test_a_failure_adds_the_advice_to_fix_first(self) -> None:
        assert "Fix the failures first" in report_text([OK, FAIL])

    @pytest.mark.parametrize("findings", [[OK], [OK, WARN], []])
    def test_without_a_failure_there_is_no_such_advice(self, findings: list[Finding]) -> None:
        assert "Fix the failures first" not in report_text(findings)

    def test_a_report_without_checks_is_still_a_report(self) -> None:
        assert report_text([]).splitlines()[-1] == "0 checks: 0 ok, 0 warn, 0 fail."


class TestTheDocument:
    def test_it_has_the_worst_status_the_counts_and_every_check_in_order(self) -> None:
        document = report_document([OK, WARN, FAIL])

        assert document["status"] == "fail"
        assert document["counts"] == {"ok": 1, "warn": 1, "fail": 1}
        assert [c["check"] for c in objects_at(document, "checks")] == ["python", "key", "ffprobe"]

    def test_a_check_has_its_four_fields_and_a_fix_only_when_it_is_not_ok(self) -> None:
        checks = report_document([OK, WARN])["checks"]

        assert checks == [
            {"check": "python", "status": "ok", "detail": "Python 3.12.3", "fix": None},
            {"check": "key", "status": "warn", "detail": "FAL_KEY is set", "fix": "unset FAL_KEY"},
        ]

    def test_it_can_be_written_as_json(self) -> None:
        document = report_document([OK, WARN, FAIL])

        assert json.loads(json.dumps(document)) == document


class TestStatus:
    @pytest.mark.parametrize(
        ("findings", "worst"),
        [
            ([], "ok"),
            ([OK], "ok"),
            ([OK, WARN], "warn"),
            ([WARN, WARN], "warn"),
            ([OK, WARN, FAIL], "fail"),
            ([FAIL, OK], "fail"),
        ],
    )
    def test_the_worst_status_wins(self, findings: list[Finding], worst: str) -> None:
        assert worst_of(findings) == worst

    def test_counts_name_every_status_even_when_none_has_it(self) -> None:
        assert counts_of([OK]) == {"ok": 1, "warn": 0, "fail": 0}
