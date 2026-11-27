"""Resolve's crash archive: what its newest entry says about the last time Resolve went down."""

from __future__ import annotations

import logging
import re
import signal
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dvrkit.backup_gate import describe_age
from dvrkit.launcher import account_home
from dvrkit.report import clipped

logger = logging.getLogger(__name__)

# The archive only grows and the newest entry is its last, so only the end is read.
MAX_READ = 256 * 1024
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# What a process raises by faulting; a hangup or a kill means somebody ended it on purpose.
FAULT_SIGNALS = frozenset(
    {signal.SIGILL, signal.SIGABRT, signal.SIGBUS, signal.SIGFPE, signal.SIGSEGV}
)
_SEPARATOR = re.compile(r"^-{20,}[ \t]*$", re.MULTILINE)
# ctime without the locale: `#TIME Sun Oct 18 00:35:02 2026 - Uptime 00:06:03 (hh:mm:ss)`.
_TIME = re.compile(
    r"^#TIME \w{3} (?P<month>\w{3}) +(?P<day>\d+) (?P<clock>\d\d:\d\d:\d\d) (?P<year>\d{4})"
    r"(?: - Uptime (?P<hours>\d+):(?P<minutes>\d\d):(?P<seconds>\d\d))?",
    re.MULTILINE,
)
_PROGRAM = re.compile(r"^#PROGRAM_NAME (?P<name>.+?)[ \t]*$", re.MULTILINE)
_SIGNAL = re.compile(r"^Signal Number = (?P<number>\d+)[ \t]*$", re.MULTILINE)


def default_crash_archive() -> Path:
    return account_home() / ".local" / "share" / "DaVinciResolve" / "crash_archive.txt"


@dataclass(frozen=True)
class CrashRecord:
    when: float
    uptime: float | None
    program: str
    signal_number: int | None

    @property
    def is_fault(self) -> bool:
        """True for a crash proper; an entry without a signal cannot be told from a normal end."""
        return self.signal_number in FAULT_SIGNALS

    @property
    def signal_label(self) -> str:
        if self.signal_number is None:
            return "no signal recorded"
        try:
            return f"signal {self.signal_number} ({signal.Signals(self.signal_number).name})"
        except ValueError:
            return f"signal {self.signal_number}"

    def describe(self) -> str:
        stamp = datetime.fromtimestamp(self.when).strftime("%Y-%m-%d %H:%M:%S")
        after = f", {describe_age(self.uptime)} after it started" if self.uptime is not None else ""
        return f"{self.signal_label} on {stamp}{after} ({clipped(self.program)})"


def parse_newest(text: str) -> CrashRecord | None:
    """The last entry of the archive; an unreadable last entry is None, not an older one."""
    last = _SEPARATOR.split(text)[-1]
    return _parse_entry(last) if last.strip() else None


def read_newest(path: Path, max_read: int = MAX_READ) -> CrashRecord | None:
    """The newest crash in the archive file, or None when there is no file or no entry."""
    if max_read < 1:
        raise ValueError(f"max_read must be at least 1, got {max_read}")
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            handle.seek(max(0, size - max_read))
            data = handle.read()
    except FileNotFoundError:
        logger.debug("no crash archive at %s", path)
        return None
    return parse_newest(data.decode("utf-8", errors="replace"))


def _parse_entry(block: str) -> CrashRecord | None:
    stamp = _TIME.search(block)
    if stamp is None:
        logger.warning("the newest crash entry has no readable #TIME line")
        return None
    try:
        when = _epoch(stamp)
    except ValueError as error:
        logger.warning("a crash entry has a date that does not exist: %s", error)
        return None
    program = _PROGRAM.search(block)
    number = _SIGNAL.search(block)
    return CrashRecord(
        when=when,
        uptime=_uptime(stamp),
        program=program["name"] if program else "unknown program",
        signal_number=int(number["number"]) if number else None,
    )


def _epoch(stamp: re.Match[str]) -> float:
    """The entry's own local time; Resolve writes it in English whatever the locale is."""
    if stamp["month"] not in MONTHS:
        raise ValueError(f"unknown month {stamp['month']!r}")
    month = MONTHS.index(stamp["month"]) + 1
    hour, minute, second = (int(part) for part in stamp["clock"].split(":"))
    return datetime(int(stamp["year"]), month, int(stamp["day"]), hour, minute, second).timestamp()


def _uptime(stamp: re.Match[str]) -> float | None:
    if stamp["hours"] is None:
        return None
    return int(stamp["hours"]) * 3600.0 + int(stamp["minutes"]) * 60 + int(stamp["seconds"])
