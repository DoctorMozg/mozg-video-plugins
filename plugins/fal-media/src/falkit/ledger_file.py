"""The ledger file and the lock that lets one process at a time write to it."""

from __future__ import annotations

import errno
import fcntl
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Protocol

from falkit.config import LOCK_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.validate import require_non_negative

LOG = logging.getLogger(__name__)

FOLDER_MODE = 0o700
FILE_MODE = 0o600
LOCK_POLL_SECONDS = 0.02


class LedgerStorageError(FalError):
    """The ledger or its lock cannot be read or written; nothing was changed."""


class LockTimeoutError(LedgerStorageError):
    """Another process held the lock for the whole wait."""


class LedgerLock(Protocol):
    """What the ledger needs of a lock: one holder at a time, released however the block ends."""

    def hold(self) -> AbstractContextManager[None]: ...


def ensure_folder(path: Path, what: str = "ledger") -> None:
    """Makes the folder of the ledger, private to the user when it is new."""
    try:
        path.mkdir(parents=True, exist_ok=True, mode=FOLDER_MODE)
    except OSError as error:
        raise LedgerStorageError(
            f"cannot create the {what} folder {path}: {error.strerror or error}"
        ) from error


class FileLock:
    """An exclusive flock on a file of its own, so that readers of the ledger never wait."""

    def __init__(
        self,
        path: Path,
        timeout: float = LOCK_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        what: str = "ledger",
    ) -> None:
        self._path = path
        self._timeout = require_non_negative(timeout, "timeout")
        self._clock = clock
        self._sleep = sleep
        # Names the file in a message, since other append-only files share this lock.
        self._what = what

    @contextmanager
    def hold(self) -> Iterator[None]:
        descriptor = self._open()
        try:
            self._acquire(descriptor)
            yield
        finally:
            # Closing the descriptor drops the flock, also when the process dies at once after.
            os.close(descriptor)

    def _open(self) -> int:
        ensure_folder(self._path.parent, self._what)
        try:
            return os.open(self._path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, FILE_MODE)
        except OSError as error:
            raise LedgerStorageError(
                f"cannot open the {self._what} lock {self._path}: {error.strerror or error}"
            ) from error

    def _acquire(self, descriptor: int) -> None:
        deadline = self._clock() + self._timeout
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if self._clock() >= deadline:
                    LOG.warning(
                        "the %s lock %s stayed taken for %g s",
                        self._what,
                        self._path,
                        self._timeout,
                    )
                    raise LockTimeoutError(
                        f"the {self._what} lock {self._path} was held by another process for "
                        f"{self._timeout:g} s; try again in a moment"
                    ) from None
                self._sleep(LOCK_POLL_SECONDS)
            except OSError as error:
                raise LedgerStorageError(
                    f"cannot lock the {self._what} {self._path}: {error.strerror or error}"
                ) from error


class LedgerFile:
    """The append-only file of rows. A row is written whole, with its newline, in one call."""

    def __init__(self, path: Path, what: str = "ledger") -> None:
        self._path = path
        self._what = what

    @property
    def path(self) -> Path:
        return self._path

    def read(self) -> bytes:
        """The whole file; an absent file is an empty ledger."""
        try:
            return self._path.read_bytes()
        except FileNotFoundError:
            return b""
        except OSError as error:
            raise LedgerStorageError(
                f"cannot read the {self._what} {self._path}: {error.strerror or error}"
            ) from error

    def append(self, data: bytes) -> None:
        """Adds rows at the end and syncs them; a failed write is cut off again, not left half."""
        if not isinstance(data, bytes) or not data.endswith(b"\n"):
            raise ValueError("rows must be bytes that end with a newline")
        ensure_folder(self._path.parent, self._what)
        existed = self._path.exists()
        try:
            descriptor = os.open(
                self._path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, FILE_MODE
            )
        except OSError as error:
            raise LedgerStorageError(
                f"cannot open the {self._what} {self._path}: {error.strerror or error}"
            ) from error
        try:
            size = os.fstat(descriptor).st_size
            # A crash can leave the last row without its newline; this one must not be glued to it.
            glue = b"\n" if size and os.pread(descriptor, 1, size - 1) != b"\n" else b""
            self._write_all(descriptor, glue + data, size)
        except OSError as error:
            raise LedgerStorageError(
                f"cannot write to the {self._what} {self._path}: {error.strerror or error}"
            ) from error
        finally:
            os.close(descriptor)
        if not existed:
            self._sync_folder()

    def _write_all(self, descriptor: int, data: bytes, size: int) -> None:
        view = memoryview(data)
        try:
            while view:
                written = os.write(descriptor, view)
                if written <= 0:
                    raise OSError(errno.EIO, "the write stored nothing")
                view = view[written:]
            os.fsync(descriptor)
        except OSError:
            self._cut_back(descriptor, size)
            raise

    def _cut_back(self, descriptor: int, size: int) -> None:
        try:
            os.ftruncate(descriptor, size)
        except OSError as error:
            LOG.warning("the %s %s may end in a partial row: %s", self._what, self._path, error)

    def _sync_folder(self) -> None:
        # The new directory entry must survive a power cut as well as the rows in the file.
        try:
            folder = os.open(self._path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
        except OSError as error:
            LOG.debug("the folder of %s could not be synced: %s", self._path, error)
