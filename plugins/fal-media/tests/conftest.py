"""Fixtures shared by the fal-media plugin tests."""

from __future__ import annotations

import json
import os
import pwd
import socket
import sys
import tempfile
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest

# The suite-wide pytest config lists no fal-media folder, so the helper modules here need this.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fal_hook_docs import TODAY, GuardOn, toy_models
from fal_journal_docs import JournalRig
from fal_judge_docs import toy_plan
from fal_judge_rig import JudgeRig, build_rig
from fal_ledger_docs import NOON, BrokenLock, FakeClock, encoded, utc_day
from fal_main_docs import FrozenDate, Hook, run_hook
from fal_page_docs import Film, Opened, PageRig, harbour_film, page_command
from fal_plan_docs import Json, MakeFile
from fal_recast_docs import Rig, rig_on
from fal_seen_docs import store_on
from falkit.config import hook_home_record
from falkit.estimate import Estimator
from falkit.hook_post import PostRecorder
from falkit.hook_pre import PreGuard
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.ledger_file import LedgerFile
from falkit.models import Models
from falkit.seen_store import SeenStore
from falkit.tools import ToolTable
from falkit.upload_records import UploadRecords


@pytest.fixture(scope="session", autouse=True)
def real_hook_record(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Fails the run if a hook it started recorded a throwaway data home in the account's home."""
    record = hook_home_record()
    yield
    try:
        named = json.loads(record.read_text(encoding="utf-8")).get("data_home")
    except FileNotFoundError:
        return
    # With xdist each worker has its own base folder; its parent holds them all.
    root = tmp_path_factory.getbasetemp().parent.resolve()
    if isinstance(named, str) and Path(named).resolve().is_relative_to(root):
        pytest.fail(f"a test wrote the real hook record {record}: it names {named}")


@pytest.fixture(scope="session")
def homes(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # One parent for all homes: a numbered mktemp per test rescans an ever larger folder.
    return tmp_path_factory.mktemp("homes")


@pytest.fixture(autouse=True)
def fal_home(homes: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Points every home folder variable at a throwaway one, so no test sees a real ledger."""
    root = Path(tempfile.mkdtemp(dir=homes))
    monkeypatch.setenv("HOME", str(root / "user"))
    for name in ("DATA", "STATE", "CONFIG", "CACHE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(root / "xdg" / name.lower()))
    data = root / "fal-media"
    monkeypatch.setenv("FAL_MEDIA_HOME", str(data))
    monkeypatch.setenv("FAL_MEDIA_LOGIN_HOME", str(root / "login"))
    # A test that hands the hook its own environment must not reach the account's real home.
    login = str(root / "login")
    account = pwd.struct_passwd(("test", "x", os.getuid(), os.getgid(), "", login, ""))
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: account)
    return data


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes any attempt to open a socket fail the test, whatever the code under test does."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def no_disk_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    # A real fsync waits for the disk on every ledger row; fstat still refuses a bad descriptor.
    # The tests of syncing patch os.fsync again over this.
    monkeypatch.setattr(os, "fsync", os.fstat)


@pytest.fixture
def open_umask() -> Iterator[None]:
    """A permissive umask for the test process, so a private file proves the hook did it."""
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@pytest.fixture
def make_file(tmp_path: Path) -> Callable[[str, bytes | str], Path]:
    """Writes a file under the test folder, folders included, and returns its path."""

    def write(name: str, content: bytes | str) -> Path:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    return write


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOON)


@pytest.fixture
def ledger(fal_home: Path, clock: FakeClock) -> Ledger:
    """The ledger of the test home, on the fake clock and a calendar that ignores the zone."""
    return Ledger(fal_home, clock=clock, day_of=utc_day)


@pytest.fixture
def seen_store(fal_home: Path, clock: FakeClock) -> SeenStore:
    """The store of seen answers in the test home, on the fake clock and a zone-free calendar."""
    return store_on(fal_home, clock)


@pytest.fixture
def upload_records(fal_home: Path, clock: FakeClock) -> UploadRecords:
    """The upload records of the test home, on the fake clock."""
    return UploadRecords(fal_home, clock=clock)


@pytest.fixture
def journal(fal_home: Path, clock: FakeClock) -> Journal:
    """The journal of the test home, on the fake clock."""
    return Journal(fal_home, clock=clock)


@pytest.fixture
def journal_rig(journal: Journal, clock: FakeClock) -> JournalRig:
    """Writes sent, outcome and verdict rows into the journal of the test home."""
    return JournalRig(journal, clock)


@pytest.fixture
def put_rows(ledger: Ledger) -> Callable[..., None]:
    """Writes rows into the ledger file as if earlier hooks had appended them."""

    def put(*rows: Event) -> None:
        if rows:
            LedgerFile(ledger.path).append(encoded(*rows))

    return put


@pytest.fixture
def put_raw(ledger: Ledger) -> Callable[[bytes], None]:
    """Appends bytes to the ledger file as they are: a damaged line, or a cut-off last row."""

    def put(data: bytes) -> None:
        ledger.path.parent.mkdir(parents=True, exist_ok=True)
        with ledger.path.open("ab") as handle:
            handle.write(data)

    return put


@pytest.fixture
def guard_on(ledger: Ledger) -> GuardOn:
    """Builds a guard that believes it is the given day, to age the prices it reads."""

    def build(day: date, models: Models | None = None) -> PreGuard:
        chosen = models if models is not None else toy_models()
        return PreGuard(ToolTable.load(), Estimator(chosen, today=lambda: day), ledger)

    return build


@pytest.fixture
def guard(guard_on: GuardOn) -> PreGuard:
    return guard_on(TODAY)


@pytest.fixture
def locked_out_guard(fal_home: Path, clock: FakeClock) -> PreGuard:
    """A guard whose ledger lock can never be taken."""
    locked_out = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)
    models = toy_models()
    return PreGuard(ToolTable.load(), Estimator(models, today=lambda: TODAY), locked_out)


@pytest.fixture
def recorder(ledger: Ledger) -> PostRecorder:
    """The Post hook's recorder on the test ledger, pricing late reservations on TODAY."""
    models = toy_models()
    return PostRecorder(ToolTable.load(), Estimator(models, today=lambda: TODAY), ledger)


@pytest.fixture
def locked_out_recorder(fal_home: Path, clock: FakeClock) -> PostRecorder:
    """A recorder whose ledger lock can never be taken."""
    locked_out = Ledger(fal_home, clock=clock, lock=BrokenLock(), day_of=utc_day)
    models = toy_models()
    return PostRecorder(ToolTable.load(), Estimator(models, today=lambda: TODAY), locked_out)


@pytest.fixture
def frozen_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    """The estimator's calendar stands still on TODAY, for tests that run the real price data."""
    monkeypatch.setattr("falkit.estimate.date", FrozenDate)


@pytest.fixture
def hook() -> Hook:
    """Runs the hook command on a payload, as `guard.py` does."""
    return run_hook


@pytest.fixture
def opened() -> Opened:
    """Stands for the browser: records the pages the command asked to open."""
    return Opened()


@pytest.fixture
def page(ledger: Ledger, opened: Opened) -> PageRig:
    """`falkit review-page` on the test ledger, with a fixed clock and the recording opener."""
    return PageRig(page_command(ledger, opened), opened)


@pytest.fixture
def film(make_file: MakeFile) -> Film:
    """A film folder whose plan names it: a plate, three shots and a narration line."""
    return harbour_film(make_file)


@pytest.fixture
def make_rig(
    make_file: MakeFile,
    ledger: Ledger,
    upload_records: UploadRecords,
    put_rows: Callable[..., None],
) -> Callable[..., Rig]:
    """Lays a film with fetched takes in the ledger, and gives the recast command to run on it."""

    def build(**laid: object) -> Rig:
        return rig_on(make_file, ledger, upload_records, put_rows, **laid)

    return build


@pytest.fixture
def make_judge(
    make_file: MakeFile,
    ledger: Ledger,
    upload_records: UploadRecords,
    put_rows: Callable[..., None],
    journal: Journal,
) -> Callable[..., JudgeRig]:
    """Writes a plan of the given requests and gives the judge command to run on it."""

    def build(*requests: Json, **changes: object) -> JudgeRig:
        document = toy_plan(*requests, **changes)
        return build_rig(make_file, ledger, upload_records, put_rows, journal, document)

    return build
