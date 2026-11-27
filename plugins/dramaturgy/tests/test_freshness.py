"""Freshness of verified facts: the 90-day rule, its edges and the inputs it refuses."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from dramakit.freshness import STALE_AFTER_DAYS, Freshness, classify

TODAY = date(2026, 10, 19)


def days_ago(count: int) -> date:
    return TODAY - timedelta(days=count)


class TestClassify:
    def test_the_rule_is_ninety_days(self) -> None:
        assert STALE_AFTER_DAYS == 90

    @pytest.mark.parametrize("age", [0, 1, 45, 89, 90])
    def test_up_to_and_including_the_ninetieth_day_is_fresh(self, age: int) -> None:
        assert classify(days_ago(age), TODAY) is Freshness.FRESH

    @pytest.mark.parametrize("age", [91, 92, 365, 3650])
    def test_from_the_ninety_first_day_it_is_stale(self, age: int) -> None:
        assert classify(days_ago(age), TODAY) is Freshness.STALE

    def test_a_fact_never_checked_is_untested_and_not_stale(self) -> None:
        assert classify(None, TODAY) is Freshness.UNTESTED

    @pytest.mark.parametrize("ahead", [1, 2, 400])
    def test_a_check_dated_after_today_is_neither_fresh_nor_stale(self, ahead: int) -> None:
        assert classify(TODAY + timedelta(days=ahead), TODAY) is Freshness.FUTURE

    def test_the_count_crosses_a_leap_day(self) -> None:
        today = date(2024, 3, 1)

        assert classify(date(2023, 12, 2), today) is Freshness.FRESH
        assert classify(date(2023, 12, 1), today) is Freshness.STALE

    def test_the_labels_are_the_words_shown_to_people(self) -> None:
        assert [member.value for member in Freshness] == ["fresh", "stale", "UNTESTED", "future"]

    @pytest.mark.parametrize(
        "value",
        [datetime(2026, 10, 19, tzinfo=UTC), "2026-10-19", 20261019, None],
        ids=["datetime", "text", "int", "none"],
    )
    def test_today_must_be_a_plain_date(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=re.escape(f"today must be a date without a time, got {value!r}")
        ):
            classify(days_ago(1), value)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "value",
        [datetime(2026, 10, 1, tzinfo=UTC), "2026-10-01", 20261001],
        ids=["datetime", "text", "int"],
    )
    def test_the_check_date_must_be_a_plain_date(self, value: object) -> None:
        with pytest.raises(
            ValueError, match=re.escape(f"verified_on must be a date without a time, got {value!r}")
        ):
            classify(value, TODAY)  # type: ignore[arg-type]
