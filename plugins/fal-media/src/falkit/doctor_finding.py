"""One line of the doctor's report: the check, how it came out, what was found, what to do."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

Status = Literal["ok", "warn", "fail"]
STATUSES: tuple[Status, ...] = get_args(Status)
# A line of the report names this many items and counts the rest, so it stays one line.
MAX_NAMED = 5


@dataclass(frozen=True)
class Finding:
    """What one check found; anything but ok says how to put it right."""

    check: str
    status: Status
    detail: str
    fix: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}, got {self.status!r}")
        if not self.check.strip() or not self.detail.strip():
            raise ValueError("a finding needs a check name and a detail")
        if (self.status == "ok") == bool(self.fix.strip()):
            raise ValueError("a finding has a fix when it is not ok, and only then")


def ok(check: str, detail: str) -> Finding:
    return Finding(check, "ok", detail)


def warn(check: str, detail: str, fix: str) -> Finding:
    return Finding(check, "warn", detail, fix)


def fail(check: str, detail: str, fix: str) -> Finding:
    return Finding(check, "fail", detail, fix)


def and_more(shown: int, total: int) -> str:
    """The tail of a list that names only the first `shown` of `total` items."""
    return f" and {total - shown} more" if total > shown else ""
