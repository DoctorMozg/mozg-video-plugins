"""How checks are named, and how the checks of many groups are counted."""

from __future__ import annotations

import re

import pytest
from dramakit.check_names import CHECK_NAME, counts_by_group, group_of


class TestCheckName:
    @pytest.mark.parametrize(
        "name", ["speech.band", "plan.same_size_runs", "a1.b2", "x.y", "my_group.my_check"]
    )
    def test_a_group_a_dot_and_a_check_in_lower_case_is_a_name(self, name: str) -> None:
        assert CHECK_NAME.fullmatch(name) is not None

    @pytest.mark.parametrize(
        "name",
        [
            "",
            "speech",
            "speech.",
            ".band",
            "speech.band.extra",
            "Speech.band",
            "speech.Band",
            "1speech.band",
            "speech.1band",
            "speech-x.band",
            "speech.band ",
            "speech band",
        ],
    )
    def test_anything_else_is_not(self, name: str) -> None:
        assert CHECK_NAME.fullmatch(name) is None


class TestGroupOf:
    @pytest.mark.parametrize(
        ("check", "group"),
        [("budget.window", "budget"), ("fountain.parses", "fountain"), ("a1.b2", "a1")],
    )
    def test_the_group_is_the_part_before_the_dot(self, check: str, group: str) -> None:
        assert group_of(check) == group

    @pytest.mark.parametrize("check", ["speech", "reviewer", "", "speech.band.extra"])
    def test_text_that_is_no_check_name_is_refused_with_the_form_of_a_name(
        self, check: str
    ) -> None:
        said = (
            f"{check!r} is not a check name; a check name is a group, a dot and the check, "
            "such as speech.band"
        )

        with pytest.raises(ValueError, match=f"^{re.escape(said)}$"):
            group_of(check)


class TestCountsByGroup:
    def test_each_group_is_counted_and_the_groups_come_in_alphabetical_order(self) -> None:
        checks = ["speech.a", "plan.b", "speech.c", "budget.d", "plan.e", "speech.f"]

        assert counts_by_group(checks) == "budget 1, plan 2, speech 3"

    def test_nothing_to_count_is_an_empty_text(self) -> None:
        assert counts_by_group([]) == ""

    def test_any_iterable_of_names_is_counted(self) -> None:
        assert counts_by_group(name for name in ("vocab.a", "vocab.b")) == "vocab 2"

    def test_a_text_that_is_no_check_name_is_refused(self) -> None:
        with pytest.raises(ValueError, match="'oops' is not a check name"):
            counts_by_group(["speech.a", "oops"])
