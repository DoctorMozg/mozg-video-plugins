"""How old a verified fact is: every number the plugin ships goes stale after 90 days."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from enum import StrEnum

STALE_AFTER_DAYS = 90

# Commands take the clock as an argument, so a test can set the day.
Clock = Callable[[], date]
Moment = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp_of(moment: datetime) -> str:
    """The time as the written documents give it, in UTC to the second."""
    if moment.tzinfo is None:
        raise ValueError("the clock gave a time with no time zone")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Freshness(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    # A fact that was never checked against its source is shown as such, not as a stale one.
    UNTESTED = "UNTESTED"
    # A date after today is a typo or a wrong clock; neither makes a fact fresh.
    FUTURE = "future"


def _require_day(value: object, name: str) -> date:
    # A datetime is a date too, and subtracting one from the other raises a TypeError.
    if type(value) is not date:
        raise ValueError(f"{name} must be a date without a time, got {value!r}")
    return value


def classify(verified_on: date | None, today: date) -> Freshness:
    """FRESH up to and including day 90 after the check, STALE from day 91."""
    today = _require_day(today, "today")
    if verified_on is None:
        return Freshness.UNTESTED
    age = (today - _require_day(verified_on, "verified_on")).days
    if age < 0:
        return Freshness.FUTURE
    return Freshness.STALE if age > STALE_AFTER_DAYS else Freshness.FRESH
