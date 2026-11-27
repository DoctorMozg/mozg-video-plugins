"""Time stamps as dvrkit writes them: ISO-8601 UTC in documents, a compact form in file names."""

from __future__ import annotations

from datetime import UTC, datetime

from dvrkit.report import quoted

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# Sorts as text and holds nothing a file system objects to; the caller chooses the zone.
COMPACT_FORMAT = "%Y%m%d-%H%M%S"


def utc_stamp(when: datetime) -> str:
    """UTC with a Z and whole seconds, which is how every document of the plugin dates itself."""
    if not isinstance(when, datetime) or when.tzinfo is None:
        raise ValueError(f"when must be a timezone-aware datetime, got {quoted(when)}")
    return when.astimezone(UTC).strftime(UTC_FORMAT)


def utc_stamp_at(seconds: float) -> str:
    """`utc_stamp` of a clock reading in seconds since the epoch; no date, no stamp."""
    try:
        return utc_stamp(datetime.fromtimestamp(seconds, UTC))
    except (OverflowError, OSError, ValueError, TypeError) as error:
        raise ValueError(f"clock gave {quoted(seconds)}, which is no time of day") from error
