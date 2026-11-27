"""Builders for Resolve crash-archive entries, and for an archive file."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

PROGRAM = "DaVinci Resolve Studio v21.1.1.0010 (Linux/Clang x86_64)"
FRAMES = (
    "/opt/resolve/bin/resolve() [0x3bc204b]\n/lib/x86_64-linux-gnu/libc.so.6(abort+0xdf) [0x7f18]\n"
)
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
SEGV = 11


def entry(
    stamp: str = "Sun Oct 18 00:35:02 2026",
    uptime: str | None = "00:06:03",
    program: str | None = PROGRAM,
    number: int | None = 6,
) -> str:
    """One archive entry laid out the way Resolve writes it."""
    lines = ["-" * 70]
    lines.append(f"#TIME {stamp}" + (f" - Uptime {uptime} (hh:mm:ss)" if uptime else ""))
    if program is not None:
        lines.append(f"#PROGRAM_NAME {program}")
    lines += ["#BMD_ARCHITECTURE x86_64", "#OS Linux", "", FRAMES.rstrip("\n")]
    if number is not None:
        lines.append(f"Signal Number = {number}")
    return "\n".join(lines) + "\n\n"


def epoch(year: int, month: int, day: int, hour: int, minute: int, second: int) -> float:
    return datetime(year, month, day, hour, minute, second).timestamp()


def ctime(timestamp: float) -> str:
    """A time as an entry prints it: English names whatever the locale, the day padded to two."""
    moment = datetime.fromtimestamp(timestamp)
    weekday, month = _WEEKDAYS[moment.weekday()], _MONTHS[moment.month - 1]
    return f"{weekday} {month} {moment.day:2d} {moment:%H:%M:%S} {moment.year}"


def hours(seconds: float) -> str:
    """A duration as hh:mm:ss, with as many hours as it takes."""
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


def crash_at(timestamp: float, uptime: float | None = 3 * 3600.0, number: int | None = SEGV) -> str:
    """An entry for a crash at `timestamp` (whole seconds), `uptime` seconds after the start."""
    return entry(ctime(timestamp), None if uptime is None else hours(uptime), number=number)


def write_archive(path: Path, *entries: str) -> Path:
    path.write_text("".join(entries), encoding="utf-8")
    return path
