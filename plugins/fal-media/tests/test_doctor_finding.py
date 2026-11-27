"""A line of the doctor's report: a check name, a status, a detail, and a fix when not ok."""

from __future__ import annotations

from typing import cast

import pytest
from falkit.doctor_finding import MAX_NAMED, STATUSES, Finding, Status, and_more, fail, ok, warn


class TestBuilding:
    def test_the_builders_set_the_status(self) -> None:
        assert [f.status for f in (ok("a", "x"), warn("a", "x", "do"), fail("a", "x", "do"))] == [
            "ok",
            "warn",
            "fail",
        ]

    def test_the_statuses_are_those_three_in_that_order(self) -> None:
        assert STATUSES == ("ok", "warn", "fail")

    def test_the_fields_are_kept_as_given(self) -> None:
        found = fail("budget", "no budget is set", "run falkit budget set")

        assert (found.check, found.detail, found.fix) == (
            "budget",
            "no budget is set",
            "run falkit budget set",
        )


class TestRefusals:
    def test_an_ok_finding_has_no_fix(self) -> None:
        with pytest.raises(ValueError, match=r"has a fix when it is not ok"):
            Finding("a", "ok", "fine", "do something")

    @pytest.mark.parametrize("status", ["warn", "fail"])
    @pytest.mark.parametrize("fix", ["", "   "])
    def test_a_finding_that_is_not_ok_needs_a_fix(self, status: str, fix: str) -> None:
        with pytest.raises(ValueError, match=r"has a fix when it is not ok"):
            Finding("a", cast(Status, status), "wrong", fix)

    @pytest.mark.parametrize("status", ["", "OK", "error", "passed"])
    def test_a_status_outside_the_three_is_refused(self, status: str) -> None:
        with pytest.raises(ValueError, match=r"status must be one of"):
            Finding("a", cast(Status, status), "x", "do")

    @pytest.mark.parametrize(("check", "detail"), [("", "x"), ("  ", "x"), ("a", ""), ("a", " ")])
    def test_a_finding_needs_a_name_and_a_detail(self, check: str, detail: str) -> None:
        with pytest.raises(ValueError, match=r"needs a check name and a detail"):
            ok(check, detail)


class TestAndMore:
    def test_a_list_that_was_named_in_full_has_no_tail(self) -> None:
        assert and_more(MAX_NAMED, MAX_NAMED) == ""
        assert and_more(3, 2) == ""

    @pytest.mark.parametrize(
        ("total", "tail"), [(6, " and 1 more"), (MAX_NAMED + 10, " and 10 more")]
    )
    def test_the_items_left_out_are_counted(self, total: int, tail: str) -> None:
        assert and_more(MAX_NAMED, total) == tail
