"""Builders for Resolve debug-log lines, and for a log file that grows while a test runs."""

from __future__ import annotations

from pathlib import Path


def make_line(
    level: str = "INFO",
    message: str = "hello",
    module: str = "Main",
    stamp: str = "2026-10-19 06:30:00,692",
) -> str:
    """A line laid out like the real log: the module column is padded to 20 characters."""
    return f"0x7b652509c000 | {module:<20} | {level:<5} | {stamp} | {message}"


def append(path: Path, *lines: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.writelines(f"{line}\n" for line in lines)


def append_bytes(path: Path, data: bytes) -> None:
    with path.open("ab") as handle:
        handle.write(data)
