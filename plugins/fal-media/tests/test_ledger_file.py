"""The ledger file and its lock: whole rows, no glued rows, no half rows, one writer at a time."""

from __future__ import annotations

import errno
import fcntl
import logging
import os
import re
import stat
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType

import pytest
from falkit import ledger_file
from falkit.errors import FalError
from falkit.ledger_file import (
    FILE_MODE,
    FOLDER_MODE,
    LOCK_POLL_SECONDS,
    FileLock,
    LedgerFile,
    LedgerStorageError,
    LockTimeoutError,
    ensure_folder,
)

ROW = b'{"v":1,"kind":"note","t":1,"topic":"x"}\n'
OTHER = b'{"v":1,"kind":"note","t":2,"topic":"y"}\n'


class FakeTime:
    """A clock that moves only when somebody sleeps, so a wait of seconds takes no time."""

    def __init__(self, on_sleep: Callable[[int], None] | None = None) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []
        self._on_sleep = on_sleep

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self._on_sleep is not None:
            self._on_sleep(len(self.sleeps))


class ModuleWith:
    """A module as the code under test sees it, with some attributes replaced."""

    def __init__(self, real: ModuleType, **replaced: object) -> None:
        self._real = real
        self._replaced = replaced

    def __getattr__(self, name: str) -> object:
        return self._replaced[name] if name in self._replaced else getattr(self._real, name)


def os_with(monkeypatch: pytest.MonkeyPatch, **replaced: object) -> None:
    monkeypatch.setattr(ledger_file, "os", ModuleWith(os, **replaced))


@pytest.fixture
def ledger(tmp_path: Path) -> LedgerFile:
    return LedgerFile(tmp_path / "home" / "ledger.jsonl")


@pytest.fixture
def lock_path(tmp_path: Path) -> Path:
    return tmp_path / "home" / "ledger.lock"


def release_on_sleep(stack: ExitStack, nth: int) -> Callable[[int], None]:
    """A sleep hook that lets the lock holder go during the nth sleep."""

    def hook(count: int) -> None:
        if count == nth:
            stack.close()

    return hook


def folder_sync_fails(calls: list[int]) -> Callable[[int], None]:
    """An fsync that works on the file and fails with EINVAL on the second call, the folder's."""

    def sync(descriptor: int) -> None:
        calls.append(descriptor)
        if len(calls) == 2:
            raise OSError(errno.EINVAL, "no sync for folders here")

    return sync


def disk_fills_after_ten_bytes(calls: list[int]) -> Callable[[int, memoryview], int]:
    """A write that stores ten bytes of the first call and finds the disk full on the next."""

    def write(descriptor: int, data: memoryview) -> int:
        calls.append(len(data))
        if len(calls) == 1:
            return os.write(descriptor, bytes(data[:10]))
        raise OSError(errno.ENOSPC, "No space left on device")

    return write


def hold_repeatedly(lock: FileLock, times: int) -> None:
    for _ in range(times):
        with lock.hold():
            pass


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class TestErrors:
    def test_a_lock_timeout_is_a_kind_of_storage_error(self) -> None:
        assert issubclass(LockTimeoutError, LedgerStorageError)
        assert issubclass(LedgerStorageError, FalError)


class TestEnsureFolder:
    def test_a_new_folder_is_private_to_the_user(self, tmp_path: Path) -> None:
        ensure_folder(tmp_path / "a" / "b")

        assert mode_of(tmp_path / "a" / "b") == FOLDER_MODE == 0o700

    def test_an_existing_folder_keeps_its_mode(self, tmp_path: Path) -> None:
        folder = tmp_path / "shared"
        folder.mkdir(mode=0o755)
        folder.chmod(0o755)

        ensure_folder(folder)

        assert mode_of(folder) == 0o755

    def test_a_file_where_the_folder_should_be_is_a_storage_error_naming_it(
        self, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        with pytest.raises(LedgerStorageError) as caught:
            ensure_folder(blocker / "inner")

        assert re.fullmatch(
            rf"cannot create the ledger folder {re.escape(str(blocker / 'inner'))}: .+",
            str(caught.value),
        )
        assert isinstance(caught.value.__cause__, OSError)


class TestFileLock:
    def test_the_lock_can_be_taken_again_after_it_was_let_go(self, lock_path: Path) -> None:
        lock = FileLock(lock_path)

        with lock.hold():
            pass
        with lock.hold():
            pass

    def test_the_lock_file_is_private_and_the_folder_is_made(self, lock_path: Path) -> None:
        with FileLock(lock_path).hold():
            assert mode_of(lock_path) == FILE_MODE == 0o600
        assert lock_path.parent.is_dir()

    def test_a_second_holder_gives_up_after_the_timeout_and_says_how_long(
        self, lock_path: Path
    ) -> None:
        fake = FakeTime()
        waiter = FileLock(lock_path, timeout=0.1, clock=fake.clock, sleep=fake.sleep)

        with FileLock(lock_path).hold(), pytest.raises(LockTimeoutError) as caught, waiter.hold():
            pass

        assert str(caught.value) == (
            f"the ledger lock {lock_path} was held by another process for 0.1 s; "
            "try again in a moment"
        )
        assert fake.sleeps == [LOCK_POLL_SECONDS] * 5
        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__

    def test_a_timeout_leaves_no_descriptor_open(self, lock_path: Path) -> None:
        waiter = FileLock(lock_path, timeout=0)
        with FileLock(lock_path).hold():
            before = len(os.listdir("/proc/self/fd"))

            with pytest.raises(LockTimeoutError), waiter.hold():
                pass

            assert len(os.listdir("/proc/self/fd")) == before

    def test_the_timeout_is_logged_as_a_warning(
        self, lock_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake = FakeTime()
        waiter = FileLock(lock_path, timeout=0.04, clock=fake.clock, sleep=fake.sleep)
        caplog.set_level(logging.WARNING, logger="falkit.ledger_file")

        with FileLock(lock_path).hold(), pytest.raises(LockTimeoutError), waiter.hold():
            pass

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, f"the ledger lock {lock_path} stayed taken for 0.04 s")
        ]

    def test_a_timeout_of_zero_tries_exactly_once(self, lock_path: Path) -> None:
        fake = FakeTime()
        waiter = FileLock(lock_path, timeout=0, clock=fake.clock, sleep=fake.sleep)

        with FileLock(lock_path).hold(), pytest.raises(LockTimeoutError), waiter.hold():
            pass

        assert fake.sleeps == []

    def test_the_lock_is_won_when_the_holder_lets_go_during_the_wait(self, lock_path: Path) -> None:
        stack = ExitStack()
        stack.enter_context(FileLock(lock_path).hold())
        fake = FakeTime(on_sleep=release_on_sleep(stack, 3))
        waiter = FileLock(lock_path, timeout=5, clock=fake.clock, sleep=fake.sleep)

        with waiter.hold():
            waited = list(fake.sleeps)

        assert waited == [LOCK_POLL_SECONDS] * 3

    def test_the_lock_is_let_go_when_the_block_raises(self, lock_path: Path) -> None:
        lock = FileLock(lock_path, timeout=0)

        with pytest.raises(RuntimeError, match="boom"), lock.hold():
            raise RuntimeError("boom")

        with lock.hold():
            pass

    def test_the_lock_is_let_go_when_the_wait_times_out(self, lock_path: Path) -> None:
        holder = FileLock(lock_path)
        waiter = FileLock(lock_path, timeout=0)

        with holder.hold(), pytest.raises(LockTimeoutError), waiter.hold():
            pass

        with waiter.hold():
            pass

    @pytest.mark.parametrize("timeout", [-1, float("nan"), "5", None, True])
    def test_a_timeout_that_is_no_duration_is_refused(
        self, lock_path: Path, timeout: object
    ) -> None:
        with pytest.raises(ValueError, match="timeout must be a number, 0 or more"):
            FileLock(lock_path, timeout=timeout)  # type: ignore[arg-type]

    def test_a_folder_that_cannot_be_made_is_a_storage_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        lock = FileLock(blocker / "inner" / "ledger.lock")

        with (
            pytest.raises(LedgerStorageError, match="cannot create the ledger folder"),
            lock.hold(),
        ):
            pass

    def test_a_lock_file_that_cannot_be_opened_is_a_storage_error(self, tmp_path: Path) -> None:
        folder_as_lock = tmp_path / "ledger.lock"
        folder_as_lock.mkdir()

        message = f"cannot open the ledger lock {folder_as_lock}"

        with pytest.raises(LedgerStorageError, match=message), FileLock(folder_as_lock).hold():
            pass

    def test_a_failure_of_flock_itself_is_a_storage_error_not_a_timeout(
        self, lock_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(descriptor: int, operation: int) -> None:
            raise OSError(errno.ENOLCK, "No locks available")

        monkeypatch.setattr(ledger_file, "fcntl", ModuleWith(fcntl, flock=broken))

        lock = FileLock(lock_path)

        with (
            pytest.raises(LedgerStorageError, match=r"cannot lock the ledger .*No locks available"),
            lock.hold(),
        ):
            pass

    def test_no_descriptor_is_left_open_after_many_holds(self, lock_path: Path) -> None:
        before = len(os.listdir("/proc/self/fd"))

        hold_repeatedly(FileLock(lock_path), 20)

        assert len(os.listdir("/proc/self/fd")) == before


class TestLedgerFileRead:
    def test_an_absent_ledger_reads_as_empty(self, ledger: LedgerFile) -> None:
        assert ledger.read() == b""

    def test_the_bytes_come_back_as_they_were_written(self, ledger: LedgerFile) -> None:
        ledger.append(ROW)

        assert ledger.read() == ROW

    def test_a_ledger_that_is_a_folder_is_a_storage_error_naming_it(self, tmp_path: Path) -> None:
        path = tmp_path / "ledger.jsonl"
        path.mkdir()

        with pytest.raises(LedgerStorageError, match=f"cannot read the ledger {path}"):
            LedgerFile(path).read()

    def test_the_path_is_the_one_given(self, ledger: LedgerFile, tmp_path: Path) -> None:
        assert ledger.path == tmp_path / "home" / "ledger.jsonl"


class TestLedgerFileAppend:
    def test_the_first_row_creates_the_file_private_in_a_private_folder(
        self, ledger: LedgerFile
    ) -> None:
        ledger.append(ROW)

        assert mode_of(ledger.path) == 0o600
        assert mode_of(ledger.path.parent) == 0o700

    def test_creating_the_ledger_leaves_no_descriptor_open(self, ledger: LedgerFile) -> None:
        before = len(os.listdir("/proc/self/fd"))

        ledger.append(ROW)

        assert len(os.listdir("/proc/self/fd")) == before

    def test_rows_follow_each_other_in_the_order_they_were_added(self, ledger: LedgerFile) -> None:
        ledger.append(ROW)
        ledger.append(OTHER)

        assert ledger.read() == ROW + OTHER

    def test_several_rows_can_go_in_one_call(self, ledger: LedgerFile) -> None:
        ledger.append(ROW + OTHER)

        assert ledger.read() == ROW + OTHER

    def test_a_row_is_never_glued_to_a_last_row_that_lost_its_newline(
        self, ledger: LedgerFile
    ) -> None:
        ledger.path.parent.mkdir(parents=True)
        ledger.path.write_bytes(ROW[:-1])

        ledger.append(OTHER)

        assert ledger.read() == ROW[:-1] + b"\n" + OTHER

    def test_a_cut_off_row_is_closed_before_the_next_one_so_only_it_is_lost(
        self, ledger: LedgerFile
    ) -> None:
        ledger.append(ROW)
        ledger.path.write_bytes(ledger.read() + OTHER[:15])

        ledger.append(ROW)

        assert ledger.read() == ROW + OTHER[:15] + b"\n" + ROW

    def test_an_empty_existing_file_gets_no_leading_newline(self, ledger: LedgerFile) -> None:
        ledger.path.parent.mkdir(parents=True)
        ledger.path.write_bytes(b"")

        ledger.append(ROW)

        assert ledger.read() == ROW

    @pytest.mark.parametrize(
        "data",
        [b"", b"no newline", b'{"a":1}\r', "text\n", None, 5, bytearray(b"a\n")],
        ids=["empty", "no newline", "carriage return", "text", "none", "number", "bytearray"],
    )
    def test_data_that_is_not_whole_rows_is_refused_and_nothing_is_created(
        self, ledger: LedgerFile, data: object
    ) -> None:
        with pytest.raises(ValueError, match="rows must be bytes that end with a newline"):
            ledger.append(data)  # type: ignore[arg-type]

        assert not ledger.path.exists()

    def test_a_ledger_that_cannot_be_opened_is_a_storage_error(self, tmp_path: Path) -> None:
        path = tmp_path / "ledger.jsonl"
        path.mkdir()

        with pytest.raises(LedgerStorageError, match=f"cannot open the ledger {path}"):
            LedgerFile(path).append(ROW)

    def test_a_folder_that_cannot_be_made_is_a_storage_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        with pytest.raises(LedgerStorageError, match="cannot create the ledger folder"):
            LedgerFile(blocker / "inner" / "ledger.jsonl").append(ROW)


class TestLedgerFileDurability:
    def test_every_append_is_synced_and_the_folder_only_when_the_file_is_new(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        synced: list[str] = []

        def record(descriptor: int) -> None:
            names = {True: "folder", False: "file"}
            synced.append(names[stat.S_ISDIR(os.fstat(descriptor).st_mode)])

        os_with(monkeypatch, fsync=record)

        ledger.append(ROW)
        ledger.append(OTHER)

        assert synced == ["file", "folder", "file"]

    def test_a_folder_that_cannot_be_synced_is_no_reason_to_fail_the_append(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        os_with(monkeypatch, fsync=folder_sync_fails([]))
        caplog.set_level(logging.DEBUG, logger="falkit.ledger_file")

        ledger.append(ROW)

        assert ledger.read() == ROW
        assert any("could not be synced" in record.getMessage() for record in caplog.records)


class TestLedgerFileFailures:
    def test_a_write_that_stores_a_few_bytes_at_a_time_still_stores_all_of_them(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def three_at_a_time(descriptor: int, data: memoryview) -> int:
            return os.write(descriptor, bytes(data[:3]))

        os_with(monkeypatch, write=three_at_a_time)

        ledger.append(ROW + OTHER)

        assert ledger.read() == ROW + OTHER

    def test_a_disk_that_fills_up_midway_leaves_the_ledger_as_it_was(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger.append(ROW)
        os_with(monkeypatch, write=disk_fills_after_ten_bytes([]))

        with pytest.raises(
            LedgerStorageError, match=r"cannot write to the ledger .*No space left"
        ) as caught:
            ledger.append(OTHER)

        assert isinstance(caught.value.__cause__, OSError)
        assert ledger.read() == ROW

    def test_a_write_that_stores_nothing_is_an_error_not_an_endless_loop(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        os_with(monkeypatch, write=lambda descriptor, data: 0)

        with pytest.raises(LedgerStorageError, match="the write stored nothing"):
            ledger.append(ROW)

        assert ledger.read() == b""

    def test_a_sync_that_fails_takes_the_row_back_so_the_caller_may_trust_the_error(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        ledger.append(ROW)

        def failing(descriptor: int) -> None:
            raise OSError(errno.EIO, "Input/output error")

        os_with(monkeypatch, fsync=failing)

        with pytest.raises(LedgerStorageError, match="Input/output error"):
            ledger.append(OTHER)

        assert ledger.read() == ROW

    def test_a_row_that_cannot_be_taken_back_is_reported_in_the_log(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def failing(descriptor: int) -> None:
            raise OSError(errno.EIO, "Input/output error")

        def stuck(descriptor: int, size: int) -> None:
            raise OSError(errno.EPERM, "cannot truncate")

        os_with(monkeypatch, fsync=failing, ftruncate=stuck)
        caplog.set_level(logging.WARNING, logger="falkit.ledger_file")

        with pytest.raises(LedgerStorageError):
            ledger.append(ROW)

        assert [record.getMessage() for record in caplog.records] == [
            f"the ledger {ledger.path} may end in a partial row: [Errno 1] cannot truncate"
        ]

    def test_a_failure_leaves_no_descriptor_open(
        self, ledger: LedgerFile, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = len(os.listdir("/proc/self/fd"))

        def failing(descriptor: int, data: memoryview) -> int:
            raise OSError(errno.ENOSPC, "No space left on device")

        os_with(monkeypatch, write=failing)

        with pytest.raises(LedgerStorageError):
            ledger.append(ROW)

        assert len(os.listdir("/proc/self/fd")) == before


WHAT = "upload records"


class TestAFileThatIsNotTheLedger:
    """The upload records share the file and the lock; their messages must name them."""

    def test_a_folder_that_cannot_be_made_names_the_file_kind(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        with pytest.raises(LedgerStorageError, match=f"cannot create the {WHAT} folder"):
            ensure_folder(blocker / "inner", WHAT)

    def test_a_lock_that_stays_taken_names_the_file_kind_in_the_error_and_the_log(
        self, lock_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake = FakeTime()
        waiter = FileLock(lock_path, timeout=0.04, clock=fake.clock, sleep=fake.sleep, what=WHAT)
        caplog.set_level(logging.WARNING, logger="falkit.ledger_file")

        with FileLock(lock_path).hold(), pytest.raises(LockTimeoutError) as caught, waiter.hold():
            pass

        assert str(caught.value) == (
            f"the {WHAT} lock {lock_path} was held by another process for 0.04 s; "
            "try again in a moment"
        )
        assert [record.getMessage() for record in caplog.records] == [
            f"the {WHAT} lock {lock_path} stayed taken for 0.04 s"
        ]

    def test_a_lock_folder_that_cannot_be_made_names_the_file_kind(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        with (
            pytest.raises(LedgerStorageError, match=f"cannot create the {WHAT} folder"),
            FileLock(blocker / "inner" / "uploads.lock", what=WHAT).hold(),
        ):
            pass

    def test_a_lock_file_that_cannot_be_opened_names_the_file_kind(self, tmp_path: Path) -> None:
        folder_as_lock = tmp_path / "uploads.lock"
        folder_as_lock.mkdir()

        with (
            pytest.raises(LedgerStorageError, match=f"cannot open the {WHAT} lock"),
            FileLock(folder_as_lock, what=WHAT).hold(),
        ):
            pass

    def test_a_failure_of_flock_names_the_file_kind(
        self, lock_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(descriptor: int, operation: int) -> None:
            raise OSError(errno.ENOLCK, "No locks available")

        monkeypatch.setattr(ledger_file, "fcntl", ModuleWith(fcntl, flock=broken))

        with (
            pytest.raises(LedgerStorageError, match=f"cannot lock the {WHAT} "),
            FileLock(lock_path, what=WHAT).hold(),
        ):
            pass

    def test_a_file_that_cannot_be_read_names_the_file_kind(self, tmp_path: Path) -> None:
        path = tmp_path / "uploads.jsonl"
        path.mkdir()

        with pytest.raises(LedgerStorageError, match=f"cannot read the {WHAT} {path}"):
            LedgerFile(path, WHAT).read()

    def test_a_file_that_cannot_be_opened_names_the_file_kind(self, tmp_path: Path) -> None:
        path = tmp_path / "uploads.jsonl"
        path.mkdir()

        with pytest.raises(LedgerStorageError, match=f"cannot open the {WHAT} {path}"):
            LedgerFile(path, WHAT).append(ROW)

    def test_a_folder_that_cannot_be_made_names_the_file_kind_when_appending(
        self, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")

        with pytest.raises(LedgerStorageError, match=f"cannot create the {WHAT} folder"):
            LedgerFile(blocker / "inner" / "uploads.jsonl", WHAT).append(ROW)

    def test_a_full_disk_names_the_file_kind_and_a_row_that_stays_cut_is_logged_with_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def stuck(descriptor: int, size: int) -> None:
            raise OSError(errno.EPERM, "cannot truncate")

        file = LedgerFile(tmp_path / "uploads.jsonl", WHAT)
        os_with(monkeypatch, write=disk_fills_after_ten_bytes([]), ftruncate=stuck)
        caplog.set_level(logging.WARNING, logger="falkit.ledger_file")

        with pytest.raises(LedgerStorageError, match=f"cannot write to the {WHAT} "):
            file.append(ROW)

        assert [record.getMessage() for record in caplog.records] == [
            f"the {WHAT} {file.path} may end in a partial row: [Errno 1] cannot truncate"
        ]

    def test_the_ledger_keeps_its_own_name_when_none_is_given(self, tmp_path: Path) -> None:
        path = tmp_path / "ledger.jsonl"
        path.mkdir()

        with pytest.raises(LedgerStorageError, match="cannot read the ledger "):
            LedgerFile(path).read()
