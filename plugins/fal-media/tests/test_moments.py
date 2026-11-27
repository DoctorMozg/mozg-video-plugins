"""How a moment is written: one form for the ledger, one for status lines, two for saved answers."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import pytest
from fal_ledger_docs import NOON
from falkit.moments import file_time, ledger_time, saved_time, status_time

Writer = Callable[[float], str]

EVERY_FORM = [
    pytest.param(ledger_time, "2026-10-24T12:00:00Z", id="ledger"),
    pytest.param(status_time, "2026-10-24T12:00Z", id="status"),
    pytest.param(saved_time, "2026-10-24T12:00:00+00:00", id="saved"),
    pytest.param(file_time, "120000Z", id="file"),
]
WRITERS = [ledger_time, status_time, saved_time, file_time]


@pytest.fixture
def tokyo_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A machine whose local time is nine hours ahead of UTC."""
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


class TestLedgerTime:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0, "1970-01-01T00:00:00Z"),
            (1761393600, "2025-10-25T12:00:00Z"),
            (NOON, "2026-10-24T12:00:00Z"),
            (4102444800, "2100-01-01T00:00:00Z"),
        ],
    )
    def test_a_moment_is_written_in_utc_with_a_z(self, seconds: float, text: str) -> None:
        assert ledger_time(seconds) == text

    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (86399.9, "1970-01-01T23:59:59Z"),
            (1761393600.999, "2025-10-25T12:00:00Z"),
            (1761393599.001, "2025-10-25T11:59:59Z"),
        ],
    )
    def test_the_fraction_of_a_second_is_cut_never_rounded_up(
        self, seconds: float, text: str
    ) -> None:
        assert ledger_time(seconds) == text

    def test_an_earlier_moment_never_sorts_after_a_later_one(self) -> None:
        moments = [NOON + step * 0.4 for step in range(10)]

        written = [ledger_time(moment) for moment in moments]

        assert written == sorted(written)


class TestStatusTime:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0, "1970-01-01T00:00Z"),
            (NOON, "2026-10-24T12:00Z"),
            (NOON + 59.9, "2026-10-24T12:00Z"),
            (NOON + 60, "2026-10-24T12:01Z"),
            (NOON - 1, "2026-10-24T11:59Z"),
        ],
    )
    def test_a_moment_is_written_to_the_minute_and_never_rounded_up(
        self, seconds: float, text: str
    ) -> None:
        assert status_time(seconds) == text


class TestSavedTime:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [
            (0, "1970-01-01T00:00:00+00:00"),
            (NOON, "2026-10-24T12:00:00+00:00"),
            (NOON + 0.75, "2026-10-24T12:00:00+00:00"),
        ],
    )
    def test_a_moment_is_written_to_the_second_with_its_offset(
        self, seconds: float, text: str
    ) -> None:
        assert saved_time(seconds) == text


class TestFileTime:
    @pytest.mark.parametrize(
        ("seconds", "text"),
        [(0, "000000Z"), (NOON, "120000Z"), (NOON + 3661, "130101Z"), (NOON + 43199, "235959Z")],
    )
    def test_the_time_of_day_has_no_separator(self, seconds: float, text: str) -> None:
        assert file_time(seconds) == text


class TestEveryForm:
    @pytest.mark.usefixtures("tokyo_time")
    @pytest.mark.parametrize(("write", "text"), EVERY_FORM)
    def test_the_local_time_zone_of_the_machine_does_not_matter(
        self, write: Writer, text: str
    ) -> None:
        assert write(NOON) == text

    @pytest.mark.parametrize("write", WRITERS)
    @pytest.mark.parametrize("given", [None, "12", True, float("nan"), float("inf"), -float("inf")])
    def test_what_is_no_finite_number_is_refused(self, write: Writer, given: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a finite number"):
            write(given)  # type: ignore[arg-type]

    @pytest.mark.parametrize("write", WRITERS)
    @pytest.mark.parametrize("given", [253402300800.0, -62135596801.0, 1e18, -1e18, 1e30])
    def test_a_number_beyond_the_years_of_the_calendar_is_refused(
        self, write: Writer, given: float
    ) -> None:
        with pytest.raises(ValueError, match="no moment a calendar can write"):
            write(given)
