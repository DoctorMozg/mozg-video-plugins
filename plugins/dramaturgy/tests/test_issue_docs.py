"""The helpers that read the issues a check found."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import Issue
from issue_docs import one, paths

MakeIssue = Callable[..., Issue]


class TestPaths:
    def test_every_issue_gives_its_path_in_the_order_found(self, make_issue: MakeIssue) -> None:
        issues = [make_issue(path="shots[2]"), make_issue(path="script.beats[0]")]

        assert paths(issues) == ["shots[2]", "script.beats[0]"]

    def test_two_issues_at_one_path_give_it_twice(self, make_issue: MakeIssue) -> None:
        issues = [make_issue(path="shots"), make_issue(path="shots")]

        assert paths(issues) == ["shots", "shots"]

    def test_no_issues_give_no_paths(self) -> None:
        assert paths([]) == []


class TestOne:
    def test_the_single_issue_is_given(self, make_issue: MakeIssue) -> None:
        issue = make_issue(path="shots[1]")

        assert one([issue]) is issue

    @pytest.mark.parametrize("count", [0, 2, 3])
    def test_anything_but_a_single_issue_fails_and_says_how_many_there_were(
        self, make_issue: MakeIssue, count: int
    ) -> None:
        issues = [make_issue(path=f"shots[{place}]") for place in range(count)]

        with pytest.raises(AssertionError, match=f"expected one issue, got {count}: "):
            one(issues)

    def test_the_failure_shows_the_issues_that_were_found(self, make_issue: MakeIssue) -> None:
        issues = [make_issue(path="shots[0]"), make_issue(path="shots[4]")]

        with pytest.raises(AssertionError, match=r"shots\[4\]"):
            one(issues)
