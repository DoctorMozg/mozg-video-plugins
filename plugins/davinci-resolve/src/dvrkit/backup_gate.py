"""The backup gate behind rule G7: is there a project backup new enough to allow a change?"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dvrkit.validate import require_non_negative, require_positive

logger = logging.getLogger(__name__)

Clock = Callable[[], float]

BACKUP_SUFFIX = ".drp"
# A file stamped slightly ahead of the clock is skew; one stamped far ahead is not a backup.
CLOCK_SKEW = 60.0


@dataclass(frozen=True)
class Backup:
    path: Path
    age: float


@dataclass(frozen=True)
class BackupStatus:
    newest: Backup | None
    fresh: bool


class BackupGate:
    """Looks at the backup folder itself, so backups made by hand or by the bridge count too."""

    def __init__(self, directory: Path, max_age: float, clock: Clock = time.time) -> None:
        require_positive(max_age, "max_age")
        self._directory = directory
        self._max_age = max_age
        self._clock = clock

    @property
    def directory(self) -> Path:
        return self._directory

    @property
    def max_age(self) -> float:
        return self._max_age

    def status(self) -> BackupStatus:
        """The newest usable backup and whether it is within the age limit."""
        now = self._clock()
        newest: Backup | None = None
        try:
            with os.scandir(self._directory) as entries:
                for entry in entries:
                    backup = _backup_of(entry, now)
                    if backup is not None and (newest is None or backup.age < newest.age):
                        newest = backup
        except FileNotFoundError:
            logger.debug("the backup folder %s does not exist yet", self._directory)
        except OSError as error:
            logger.warning("cannot list the backup folder %s: %s", self._directory, error)
        return BackupStatus(newest, newest is not None and newest.age <= self._max_age)


def _backup_of(entry: os.DirEntry[str], now: float) -> Backup | None:
    """A non-empty `.drp` regular file (not a link) that is not stamped from the future."""
    if not entry.name.lower().endswith(BACKUP_SUFFIX):
        return None
    try:
        if not entry.is_file(follow_symlinks=False):
            return None
        info = entry.stat(follow_symlinks=False)
    except OSError as error:
        logger.debug("skipping %s: %s", entry.path, error)
        return None
    age = now - info.st_mtime
    if info.st_size == 0 or age < -CLOCK_SKEW:
        return None
    return Backup(Path(entry.path), max(age, 0.0))


def describe_age(seconds: float) -> str:
    """A short human age such as `45 s`, `12 min`, `3 h` or `2 days`."""
    require_non_negative(seconds, "seconds")
    if seconds < 90:
        return f"{round(seconds)} s"
    minutes = round(seconds / 60)
    if minutes < 120:
        return f"{minutes} min"
    hours = minutes // 60
    return f"{hours} h" if hours < 48 else f"{hours // 24} days"
