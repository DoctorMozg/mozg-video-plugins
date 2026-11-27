"""Follows Resolve's debug log: the lines written from now on, and a note when a new log starts."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from dvrkit.launcher import account_home

logger = logging.getLogger(__name__)

# Levels that carry no news; any other one (WARN, ERROR, or a level a later build adds) is shown.
QUIET_LEVELS = frozenset({"INFO", "DEBUG", "TRACE"})
# A runaway log must not stall the watch: whatever is left over is read on the next poll.
MAX_READ = 1 << 20
# The last few lines of a log are all that is asked for, so a file of any size costs one small read.
TAIL_READ = 64 * 1024

# "0x7b65 | Main      | INFO  | 2026-10-18 16:53:54,278 | Application state changed to Inactive"
_ENTRY = re.compile(
    r"[^|]*\|\s*(?P<module>[^|]*?)\s*\|\s*(?P<level>[A-Z]+)\s*\|"
    r"\s*(?P<stamp>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+)\s*\|\s?(?P<message>.*)"
)


def default_log_path() -> Path:
    # Resolve writes under the account's home; a session may run with another HOME.
    return account_home() / ".local" / "share" / "DaVinciResolve" / "logs" / "ResolveDebug.txt"


@dataclass(frozen=True)
class LogEntry:
    module: str
    level: str
    stamp: str
    message: str

    @property
    def notable(self) -> bool:
        return self.level not in QUIET_LEVELS


def parse_log_line(line: str) -> LogEntry | None:
    """One log line as an entry; None for the text the shared libraries write without a header."""
    match = _ENTRY.fullmatch(line)
    if match is None:
        return None
    return LogEntry(match["module"], match["level"], match["stamp"], match["message"])


def collapse(entries: Iterable[LogEntry]) -> list[tuple[LogEntry, int]]:
    """Merges entries that differ only by time; the first of each kind stands for its group."""
    firsts: dict[tuple[str, str, str], LogEntry] = {}
    counts: dict[tuple[str, str, str], int] = {}
    for entry in entries:
        key = (entry.level, entry.module, entry.message)
        firsts.setdefault(key, entry)
        counts[key] = counts.get(key, 0) + 1
    return [(entry, counts[key]) for key, entry in firsts.items()]


@dataclass(frozen=True)
class LogRead:
    """What one look at the log found: whole new lines, and whether it is a different log now."""

    lines: tuple[str, ...]
    replaced: bool = False


class LogTail:
    """Follows a text file like `tail -f`, starting at the end it has when the tail is made.
    A replaced or cut-short file is read from its start."""

    def __init__(self, path: Path, max_read: int = MAX_READ) -> None:
        if max_read < 1:
            raise ValueError(f"max_read must be at least 1 byte, got {max_read}")
        self._path = path
        self._max_read = max_read
        self._file: tuple[int, int] | None = None
        self._offset = 0
        self._partial = b""
        try:
            info = path.stat()
        except OSError as error:
            # Not there yet, or not readable: the first look decides, and says so if it fails.
            logger.info("cannot look at %s yet (%s); it will be read from the start", path, error)
            return
        self._file = (info.st_dev, info.st_ino)
        self._offset = info.st_size

    def read(self) -> LogRead:
        """The complete lines written since the last look; OSError when the file cannot be read."""
        try:
            info = self._path.stat()
            file = (info.st_dev, info.st_ino)
            # Resolve archives its log when it starts again: a new or shorter file is a restart.
            replaced = file != self._file or info.st_size < self._offset
            if replaced:
                logger.info("%s is a different file now; reading it from the start", self._path)
                self._file, self._offset, self._partial = file, 0, b""
            with self._path.open("rb") as handle:
                handle.seek(self._offset)
                data = handle.read(self._max_read)
        except FileNotFoundError:
            # Whatever file appears next is a new one, so its look starts from the beginning.
            self._file = None
            return LogRead(())
        self._offset += len(data)
        *complete, self._partial = (self._partial + data).split(b"\n")
        lines = tuple(raw.decode("utf-8", errors="replace") for raw in complete)
        return LogRead(lines, replaced)


def last_lines(path: Path, count: int, max_read: int = TAIL_READ) -> list[str]:
    """The last `count` non-blank lines of a text file, newest last; none when it is missing."""
    if count < 1 or max_read < 1:
        raise ValueError(f"count and max_read must be at least 1, got {count} and {max_read}")
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            handle.seek(max(0, size - max_read))
            data = handle.read()
    except FileNotFoundError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > max_read:
        # The read began somewhere inside a line, so the first piece is not a whole line.
        lines = lines[1:]
    return [line for line in lines if line.strip()][-count:]
