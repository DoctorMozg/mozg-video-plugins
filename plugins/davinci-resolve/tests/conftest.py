"""Fixtures shared by the davinci-resolve plugin tests."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import pytest

# The repository's pytest settings leave this folder off the path, and the tests share helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from crash_factory import crash_at, write_archive
from dvrkit.api_classes import ApiClassTable
from dvrkit.checks_packages import ModelLook, PackageLook
from dvrkit.dialogs import DialogProbe
from dvrkit.doctor import Doctor, Probes
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig
from dvrkit.guard_engine import GuardEngine, Machine
from dvrkit.init_sources import InitSources
from dvrkit.recover import (
    Recovery,
    RecoveryResult,
    RecoverySettings,
    RecoverySources,
    RecoveryTools,
)
from dvrkit.scan_bash import BashScanner
from dvrkit.script_files import TextReader
from dvrkit.session import UNTITLED, ResolveSession
from dvrkit.text_files import read_optional_text
from dvrkit.traps import Trap
from ledger_factory import make_trap
from log_factory import append
from resolve_fakes import FakeManager, FakeProject, FakeResolve, FakeUi, as_api
from resolve_fakes.host import FakeHost
from resolve_fakes.machine import FakeLauncher, FakeMachine
from resolve_fakes.project import DEFAULT_SETTINGS
from review_page_docs import Film, make_film

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
# Where the engine tests pretend the plugin is installed; its package counts as trusted code.
PLUGIN_SRC = Path("/plugin/src")
NOW = 1_800_000_000.0
# The build the fake Resolve reports; one ledger entry was checked on it, one never was.
BUILD = "21.1.1.10"
LEDGER = (make_trap("kept", (BUILD, "confirmed")), make_trap("never"))
HEALTHY_PACKAGES = (PackageLook("numpy", "numpy", "2.3.5"), PackageLook("Pillow", "PIL", "12.0.0"))
# The crash of a rig happened five minutes before NOW.
FRESH = NOW - 5 * 60
# The account and the project folder the init sources of `make_sources` belong to.
SETUP_HOME = "/home/user"
SETUP_PROJECT = Path("/work/reel")


@pytest.fixture(scope="session")
def homes(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # One parent for all homes: a numbered mktemp per test rescans an ever larger folder.
    return tmp_path_factory.mktemp("homes")


@pytest.fixture(autouse=True)
def isolated_home(homes: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keeps tests off the real home, where a stray .drp would pass for a backup."""
    home = Path(tempfile.mkdtemp(dir=homes))
    monkeypatch.setenv("HOME", str(home))
    for variable in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(variable, raising=False)
    return home


class FakeFiles:
    """A read-only file system for tests: path to text, with a record of every read."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self.files = {Path(path): text for path, text in files.items()}
        self.reads: list[Path] = []

    def __call__(self, path: Path) -> str | None:
        self.reads.append(path)
        return self.files.get(path)


class ScriptedProbe:
    """A dialog probe that answers from a script; an exception in the script is raised."""

    def __init__(
        self, answers: Iterable[bool | Exception] = (), default: bool | Exception = False
    ) -> None:
        self._answers = iter(answers)
        self._default = default
        self.looks = 0

    def is_open(self) -> bool:
        self.looks += 1
        answer = next(self._answers, self._default)
        if isinstance(answer, Exception):
            raise answer
        return answer


class ManualTime:
    """Time that passes only when the code sleeps; `at` plays things out between two polls."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []
        self._happenings: dict[int, list[Callable[[], None]]] = {}

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        for happening in self._happenings.get(len(self.sleeps), []):
            happening()

    def at(self, poll: int, happening: Callable[[], None]) -> None:
        """Runs `happening` just before the numbered poll (the first poll is number 0)."""
        self._happenings.setdefault(poll, []).append(happening)


@pytest.fixture
def manual_time() -> ManualTime:
    return ManualTime()


@pytest.fixture
def fake_files() -> Callable[[Mapping[str, str]], FakeFiles]:
    return FakeFiles


@pytest.fixture
def scripted_probe() -> type[ScriptedProbe]:
    return ScriptedProbe


@pytest.fixture(scope="session")
def plugin_root() -> Path:
    return PLUGIN_ROOT


@pytest.fixture(scope="session")
def table() -> ApiClassTable:
    return ApiClassTable.load()


@pytest.fixture(scope="session")
def render_roots() -> tuple[Path, ...]:
    return (Path("/home/user/Videos"), Path("/mnt/render"))


@pytest.fixture(scope="session")
def project_dir() -> Path:
    return Path("/work/project")


@pytest.fixture
def clock() -> Callable[[], float]:
    """A frozen clock; backup ages in tests are measured against it."""
    return lambda: NOW


@pytest.fixture
def backup_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "ResolveBackups"
    folder.mkdir()
    return folder


@pytest.fixture
def add_backup(backup_folder: Path) -> Callable[..., Path]:
    """Creates a file in the backup folder that is `age` seconds old by the frozen clock."""

    def add(name: str, *, age: float = 0.0, size: int = 16) -> Path:
        path = backup_folder / name
        path.write_bytes(b"x" * size)
        os.utime(path, (NOW - age, NOW - age))
        return path

    return add


@pytest.fixture
def healthy(add_backup: Callable[..., Path]) -> None:
    """A fresh backup, so that the rest of the fake world is all there is to report."""
    add_backup("real_20261019.drp", age=60.0)


@pytest.fixture
def config(backup_folder: Path, render_roots: tuple[Path, ...]) -> GuardConfig:
    return GuardConfig(backup_dir=backup_folder, render_roots=render_roots, backup_max_age=1800.0)


@pytest.fixture
def make_engine(
    table: ApiClassTable,
    config: GuardConfig,
    clock: Callable[[], float],
    project_dir: Path,
) -> Callable[..., GuardEngine]:
    """Builds an engine over fake files (or a custom reader) and the frozen clock."""

    def make(files: Mapping[str, str] | None = None, read: TextReader | None = None) -> GuardEngine:
        machine = Machine(
            bash=BashScanner(env={"HOME": "/home/user"}, process_command=lambda pid: None),
            read=read or FakeFiles(files or {}),
            clock=clock,
            project_dir=project_dir,
            trusted_roots=(PLUGIN_SRC,),
        )
        return GuardEngine(table.lookup, config, machine)

    return make


@pytest.fixture
def engine(make_engine: Callable[..., GuardEngine]) -> GuardEngine:
    return make_engine()


class SessionFactory(Protocol):
    def __call__(
        self, name: str = "real", dialogs: DialogProbe | None = None
    ) -> ResolveSession: ...


@pytest.fixture
def fake_manager() -> FakeManager:
    """Resolve with "real" open and holding two timelines, plus "scratch" and Untitled Project."""
    real = FakeProject("real")
    for name in ("cut", "final"):
        real.pool.CreateEmptyTimeline(name)
    real.current = None
    projects = {"real": real, "scratch": FakeProject("scratch"), UNTITLED: FakeProject(UNTITLED)}
    return FakeManager(projects, "real")


@pytest.fixture
def make_session(
    fake_manager: FakeManager, scripted_probe: type[ScriptedProbe], backup_folder: Path
) -> SessionFactory:
    """A session over the fake Resolve that sees no dialog and backs up into the temp folder."""

    def make(name: str = "real", dialogs: DialogProbe | None = None) -> ResolveSession:
        probe = dialogs if dialogs is not None else scripted_probe()
        return ResolveSession(
            as_api(FakeResolve(fake_manager)), name, dialogs=probe, backup_dir=backup_folder
        )

    return make


@dataclass(frozen=True)
class Studio:
    """A fake Resolve with one saved project open at a frame rate, and a session bound to it."""

    resolve: FakeResolve
    project: FakeProject
    session: ResolveSession


@pytest.fixture
def make_studio(scripted_probe: type[ScriptedProbe], backup_folder: Path) -> Callable[..., Studio]:
    """Builds a studio; settings replace the vertical HLG defaults one by one."""

    def make(rate: float = 30.0, name: str = "studio", **settings: str) -> Studio:
        ui = FakeUi()
        project = FakeProject(
            name, {**DEFAULT_SETTINGS, "timelineFrameRate": rate, **settings}, ui=ui
        )
        resolve = FakeResolve(FakeManager({name: project}, name), ui)
        session = ResolveSession(
            as_api(resolve), name, dialogs=scripted_probe(), backup_dir=backup_folder
        )
        return Studio(resolve, project, session)

    return make


@pytest.fixture
def studio(make_studio: Callable[..., Studio]) -> Studio:
    """A studio at 30 fps."""
    return make_studio()


@pytest.fixture
def make_probes(
    fake_manager: FakeManager,
    scripted_probe: type[ScriptedProbe],
    config: GuardConfig,
    clock: Callable[[], float],
    manual_time: ManualTime,
    tmp_path: Path,
) -> Callable[..., Probes]:
    """Probes over a healthy machine and a fake Resolve; each test swaps the source it studies."""

    def make(
        *,
        host: FakeHost | None = None,
        dialogs: DialogProbe | None = None,
        resolve: object | None = None,
        connect: Callable[[], Any] | None = None,
        read_config: Callable[[], GuardConfig] | None = None,
        ledger: Callable[[], tuple[Trap, ...]] | None = None,
        log_path: Path | None = None,
        recovery: RecoveryTools | None = None,
        timeout: float = 5.0,
        packages: Callable[[], tuple[PackageLook, ...]] | None = None,
        weights: Callable[[], tuple[ModelLook, ...]] | None = None,
        fetch: Callable[[str], Path] | None = None,
    ) -> Probes:
        volumes = ["/home/user/Videos", "/mnt/render"]
        application = resolve or FakeResolve(fake_manager, volumes=volumes)
        # Unless a test brings its own machine, the launcher starts a fake that nothing watches.
        inert = RecoveryTools(
            FakeLauncher(FakeMachine(manual_time.monotonic)), tmp_path / "crash_archive.txt"
        )
        return Probes(
            host=host or FakeHost(),
            dialogs=dialogs or scripted_probe(),
            connect=connect or (lambda: as_api(application)),
            config=read_config or (lambda: config),
            ledger=ledger or (lambda: LEDGER),
            log_path=log_path or tmp_path / "ResolveDebug.txt",
            recovery=recovery or inert,
            packages=packages or (lambda: HEALTHY_PACKAGES),
            weights=weights or (lambda: ()),
            fetch=fetch or (lambda name: tmp_path / "weights" / name),
            clock=clock,
            scripting_timeout=timeout,
            monotonic=manual_time.monotonic,
            sleep=manual_time.sleep,
        )

    return make


@pytest.fixture
def claude_files(fake_files: Callable[[Mapping[str, str]], FakeFiles]) -> FakeFiles:
    """Claude's settings files on the fake machine; a test registers servers by filling it."""
    return fake_files({})


@pytest.fixture
def make_sources(
    make_probes: Callable[..., Probes], claude_files: FakeFiles
) -> Callable[..., InitSources]:
    """Init sources over the healthy fake machine, with `claude_files` as the files it can read."""

    def make(env: Mapping[str, str] | None = None, **probe_options: Any) -> InitSources:  # noqa: ANN401
        environment = {"HOME": SETUP_HOME} if env is None else env
        doctor = Doctor(make_probes(**probe_options))
        return InitSources(doctor, claude_files, environment, SETUP_PROJECT)

    return make


@dataclass(frozen=True)
class DiskMachine:
    """Init sources over real files in a temporary home and project."""

    sources: InitSources
    home: Path
    project: Path

    @property
    def config_file(self) -> Path:
        return self.home / ".config" / "davinci-resolve" / "config.json"

    @property
    def local_file(self) -> Path:
        return self.project / ".claude" / "settings.local.json"


@pytest.fixture
def disk(tmp_path: Path, make_probes: Callable[..., Probes]) -> DiskMachine:
    """Real files, so that what dvr-init writes can be read back; Resolve is the healthy fake."""
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    sources = InitSources(Doctor(make_probes()), read_optional_text, {"HOME": str(home)}, project)
    return DiskMachine(sources, home, project)


@pytest.fixture
def frozen_connect() -> Iterator[Callable[[], Any]]:
    """A connection that never comes back, like scripting against a Resolve behind a dialog."""
    release = threading.Event()

    def connect() -> Any:  # noqa: ANN401
        release.wait(10)
        raise ResolveError("released after the test")

    yield connect
    release.set()


@dataclass
class Rig:
    """A recovery over a fake machine; `lines` is everything it said."""

    machine: FakeMachine
    launcher: FakeLauncher
    sources: RecoverySources
    # The same machine as `sources`, seen through the doctor's probes.
    probes: Probes
    manager: FakeManager
    lines: list[str]

    def run(
        self, project: str | None = None, settings: RecoverySettings | None = None
    ) -> RecoveryResult:
        return Recovery(self.sources, settings).run(project, self.lines.append)


class ScriptedConnect:
    """A connection that refuses with each given reason in turn, then answers like Resolve."""

    def __init__(
        self, resolve: object, refusals: Sequence[str] = (), time: ManualTime | None = None
    ) -> None:
        self._resolve = resolve
        self._refusals = list(refusals)
        self._time = time
        self.times: list[float] = []

    @property
    def calls(self) -> int:
        return len(self.times)

    def __call__(self) -> Any:  # noqa: ANN401
        self.times.append(self._time.now if self._time else 0.0)
        if self._refusals:
            raise ResolveError(self._refusals.pop(0))
        return as_api(self._resolve)


@pytest.fixture
def make_rig(
    manual_time: ManualTime,
    fake_manager: FakeManager,
    scripted_probe: type[ScriptedProbe],
    make_probes: Callable[..., Probes],
    tmp_path: Path,
) -> Callable[..., Rig]:
    """A crash five minutes ago, three hours into a run, on a machine that can start Resolve."""

    def make(
        *,
        crash: str | None = crash_at(FRESH),
        log: Sequence[str] | None = None,
        log_path: Path | None = None,
        host: FakeHost | None = None,
        dialogs: DialogProbe | None = None,
        connect: Callable[[], Any] | None = None,
        cannot_start: str | None = None,
        start_error: Exception | None = None,
        on_start: Callable[[], None] | None = None,
        forced_poll: int | None = None,
        ready_after: float = 8.0,
        timeout: float = 5.0,
    ) -> Rig:
        # After a crash Resolve comes up with the empty project, which is what the fake starts as.
        fake_manager.current = fake_manager.projects[UNTITLED]
        machine = FakeMachine(manual_time.monotonic, ready_after=ready_after)
        archive = tmp_path / "crash_archive.txt"
        if crash is not None:
            write_archive(archive, crash)
        log_file = log_path or tmp_path / "ResolveDebug.txt"
        if log:
            append(log_file, *log)
        launcher = FakeLauncher(
            machine,
            problem=cannot_start,
            error=start_error,
            on_start=on_start,
            forced_poll=forced_poll,
        )
        tools = RecoveryTools(launcher=launcher, crash_archive=archive)
        where = host or machine
        watching = dialogs or scripted_probe()
        reaching = connect or (lambda: as_api(FakeResolve(fake_manager)))
        sources = RecoverySources(
            host=where,
            dialogs=watching,
            connect=reaching,
            tools=tools,
            log_path=log_file,
            clock=lambda: NOW,
            monotonic=manual_time.monotonic,
            sleep=manual_time.sleep,
            scripting_timeout=timeout,
        )
        probes = make_probes(
            host=where,
            dialogs=watching,
            connect=reaching,
            log_path=log_file,
            recovery=tools,
            timeout=timeout,
        )
        return Rig(machine, launcher, sources, probes, fake_manager, [])

    return make


@pytest.fixture
def review_film(tmp_path: Path) -> Film:
    """A film folder with a manifest of two shots: s01 with its take, s02 still planned."""
    return make_film(tmp_path)
