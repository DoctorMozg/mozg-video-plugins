"""The forms in which falkit writes a moment, one per job; all of them are in UTC."""

from __future__ import annotations

from datetime import UTC, datetime

from falkit.text import quoted
from falkit.validate import is_number


def _utc(seconds: float) -> datetime:
    if not is_number(seconds):
        raise ValueError(f"seconds must be a finite number, got {quoted(seconds)}")
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError) as error:
        raise ValueError(f"seconds is no moment a calendar can write: {seconds!r}") from error


def ledger_time(seconds: float) -> str:
    """ISO 8601 to the second with a Z: the form of the ledger contract and of what mirrors it."""
    return _utc(seconds).strftime("%Y-%m-%dT%H:%M:%SZ")


def status_time(seconds: float) -> str:
    """To the minute, for the lines of a plan status, where seconds would only be noise."""
    return _utc(seconds).strftime("%Y-%m-%dT%H:%MZ")


def saved_time(seconds: float) -> str:
    """ISO 8601 to the second with a +00:00 offset: when a saved answer says it was kept."""
    return _utc(seconds).isoformat(timespec="seconds")


def file_time(seconds: float) -> str:
    """The time of day for a file name; it has no colon, so every file system takes it."""
    return _utc(seconds).strftime("%H%M%SZ")
