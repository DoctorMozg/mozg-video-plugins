"""Time stamps: the UTC form documents carry and the compact form file names carry."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone

import pytest
from conform_apply_docs import far_zone  # noqa: F401
from dvrkit.stamps import COMPACT_FORMAT, UTC_FORMAT, utc_stamp, utc_stamp_at

NOON = datetime(2026, 10, 21, 12, 0, 0, tzinfo=UTC)


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


class TestUtcStamp:
    @pytest.mark.parametrize(
        ("when", "text"),
        [
            (NOON, "2026-10-21T12:00:00Z"),
            (NOON.replace(microsecond=999_999), "2026-10-21T12:00:00Z"),
            (
                datetime(2026, 10, 21, 23, 30, tzinfo=timezone(timedelta(hours=3))),
                "2026-10-21T20:30:00Z",
            ),
            (
                datetime(2026, 10, 21, 1, 0, tzinfo=timezone(timedelta(hours=3))),
                "2026-10-20T22:00:00Z",
            ),
        ],
        ids=["utc", "microseconds-cut", "east-zone", "east-zone-over-midnight"],
    )
    def test_a_moment_is_written_in_utc_to_the_second(self, when: datetime, text: str) -> None:
        assert utc_stamp(when) == text

    @pytest.mark.parametrize(
        ("when", "shown"),
        [
            (datetime(2026, 10, 21, 12), "a datetime"),
            ("2026-10-21", "'2026-10-21'"),
            (None, "None"),
            (5, "5"),
        ],
        ids=["naive", "text", "none", "number"],
    )
    def test_a_moment_without_a_zone_is_refused(self, when: object, shown: str) -> None:
        message = f"when must be a timezone-aware datetime, got {shown}"
        with pytest.raises(ValueError, match=exactly(message)):
            utc_stamp(when)  # type: ignore[arg-type]


class TestUtcStampAt:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0, "1970-01-01T00:00:00Z"),
            (-1, "1969-12-31T23:59:59Z"),
            (1_800_000_000.0, "2027-01-15T08:00:00Z"),
            (1_700_000_000.9, "2023-11-14T22:13:20Z"),
            (253_402_300_799, "9999-12-31T23:59:59Z"),
        ],
        ids=["epoch", "before-epoch", "whole", "fraction-cut", "last second of year 9999"],
    )
    def test_a_clock_reading_is_written_in_utc_to_the_second(
        self, seconds: float, text: str
    ) -> None:
        assert utc_stamp_at(seconds) == text

    @pytest.mark.usefixtures("far_zone")
    def test_the_zone_of_the_machine_does_not_move_it(self) -> None:
        assert utc_stamp_at(1_800_000_000.0) == "2027-01-15T08:00:00Z"

    @pytest.mark.parametrize(
        ("seconds", "shown"),
        [
            (float("nan"), "nan"),
            (float("inf"), "inf"),
            (1e30, "1e+30"),
            (1e18, "1e+18"),
            (253_402_300_800, "253402300800"),
            ("noon", "'noon'"),
            (None, "None"),
            ([1], "a list"),
            (2**70, "an integer of 71 bits"),
        ],
        ids=["nan", "inf", "1e30", "1e18", "year 10000", "text", "none", "list", "huge integer"],
    )
    def test_a_reading_that_is_no_time_of_day_is_refused_by_name(
        self, seconds: object, shown: str
    ) -> None:
        message = f"clock gave {shown}, which is no time of day"
        with pytest.raises(ValueError, match=exactly(message)):
            utc_stamp_at(seconds)  # type: ignore[arg-type]

    def test_the_error_of_the_clock_is_kept_as_the_cause(self) -> None:
        with pytest.raises(ValueError, match="no time of day") as refused:
            utc_stamp_at(float("inf"))

        assert isinstance(refused.value.__cause__, OverflowError)


class TestFormats:
    def test_the_utc_form_reads_back_to_the_moment_it_was_written_from(self) -> None:
        read = datetime.strptime(utc_stamp(NOON), UTC_FORMAT).replace(tzinfo=UTC)

        assert read == NOON

    def test_the_compact_form_is_digits_and_one_dash(self) -> None:
        assert NOON.strftime(COMPACT_FORMAT) == "20261021-120000"

    @pytest.mark.parametrize(
        "gap",
        [timedelta(seconds=1), timedelta(minutes=1), timedelta(days=1), timedelta(days=40)],
        ids=["second", "minute", "day", "month"],
    )
    def test_the_compact_form_sorts_as_text_in_time_order(self, gap: timedelta) -> None:
        assert NOON.strftime(COMPACT_FORMAT) < (NOON + gap).strftime(COMPACT_FORMAT)
