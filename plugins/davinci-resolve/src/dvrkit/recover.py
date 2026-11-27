"""The two sanctioned ways to start Resolve (rule G11): again after a crash, or when none runs and
a start was asked for; a Resolve that runs is never started twice."""

from __future__ import annotations

import logging
import signal
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.backup_gate import Clock, describe_age
from dvrkit.checks_machine import SCRIPT_PORT
from dvrkit.crashes import CrashRecord, default_crash_archive, read_newest
from dvrkit.dialogs import DialogProbe, DialogStreak
from dvrkit.errors import ResolveError
from dvrkit.host import Host, Listener, Process, describe_pids
from dvrkit.launcher import Launcher, Started, SystemLauncher
from dvrkit.logtail import last_lines
from dvrkit.readings import (
    Read,
    Reading,
    ResolveFacts,
    Silent,
    Unread,
    attempt,
    attempt_within,
    read_facts,
)
from dvrkit.report import clipped
from dvrkit.session import UNTITLED, ResolveSession
from dvrkit.validate import require_positive
from dvrkit.watch import Emit, Sleep

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

logger = logging.getLogger(__name__)

# A crash older than this does not explain a Resolve that is missing now.
MAX_CRASH_AGE = 30 * 60.0
# A crash this soon after a start is a second one on the same step: reported, not retried.
MIN_UPTIME = 15 * 60.0
LOG_LINES = 8
_DIALOG = "a dialog is open in Resolve and freezes its scripting until a person dismisses it"


@dataclass(frozen=True)
class RecoveryTools:
    """What recovery needs beyond what the doctor already reads."""

    launcher: Launcher
    crash_archive: Path

    @classmethod
    def system(cls) -> RecoveryTools:
        return cls(SystemLauncher(), default_crash_archive())


@dataclass(frozen=True)
class RecoverySources:
    """Everything a recovery reads, calls or waits on, passed in so that tests need no machine."""

    host: Host
    dialogs: DialogProbe
    connect: Callable[[], Resolve]
    tools: RecoveryTools
    log_path: Path
    clock: Clock
    monotonic: Clock
    sleep: Sleep
    scripting_timeout: float


@dataclass(frozen=True)
class RecoverySettings:
    # The script server came up about 8 s after a start and a project loaded in 7 s (measured).
    wait: float = 90.0
    poll: float = 1.0
    load_timeout: float = 60.0

    def __post_init__(self) -> None:
        require_positive(self.wait, "wait")
        require_positive(self.poll, "poll")
        require_positive(self.load_timeout, "load_timeout")


@dataclass(frozen=True)
class RecoveryResult:
    pid: int
    elapsed: float
    problem: str | None

    @property
    def exit_code(self) -> int:
        return 0 if self.problem is None else 1

    def summary(self, command: str = "recover") -> str:
        if self.problem is None:
            # A recovery brings Resolve back; a launch starts it for the first time.
            done = "is back" if command == "recover" else "answers"
            return f"{command}: Resolve {done} after {self.elapsed:.0f} s (pid {self.pid})"
        return (
            f"{command}: Resolve was started (pid {self.pid}) but is not usable "
            f"after {self.elapsed:.0f} s: {self.problem}"
        )


@dataclass(frozen=True)
class Occupant:
    """What shows that a Resolve may already run: its processes, else the holders of its port."""

    processes: tuple[Process, ...] = ()
    port_owners: str = ""


def find_occupant(
    processes: Reading[list[Process]], listeners: Reading[list[Listener]]
) -> Occupant | None:
    """What holds the place of a Resolve, or None; a list that cannot be read is a ResolveError."""
    if isinstance(processes, Unread):
        raise ResolveError(
            f"cannot tell whether Resolve is running ({processes.problem}); nothing was started"
        )
    if processes.value:
        return Occupant(processes=tuple(processes.value))
    if isinstance(listeners, Unread):
        raise ResolveError(
            f"cannot tell whether port {SCRIPT_PORT} is free ({listeners.problem}); "
            "nothing was started"
        )
    holders = [listener for listener in listeners.value if listener.port == SCRIPT_PORT]
    if not holders:
        return None
    owners = {clipped(name) for holder in holders for name in holder.owners}
    return Occupant(port_owners=", ".join(sorted(owners)) or "a process that ss could not name")


def refuse_if_running(
    processes: Reading[list[Process]], listeners: Reading[list[Listener]]
) -> None:
    """A Resolve that runs is never restarted, so any doubt that none does is a refusal."""
    occupant = find_occupant(processes, listeners)
    if occupant is None:
        return
    if occupant.processes:
        raise ResolveError(
            f"Resolve is running ({describe_pids(occupant.processes)}); a running Resolve is "
            "never restarted, frozen or not: if it does not answer, dvr-doctor status says why"
        )
    raise ResolveError(
        f"port {SCRIPT_PORT} is in use by {occupant.port_owners}: a Resolve may be running under "
        "a name this tool does not know, or the port is taken; not starting a second one"
    )


def _already_running(occupant: Occupant) -> str:
    if occupant.processes:
        return f"launch: already running, {describe_pids(occupant.processes)}; nothing was started"
    # The port alone is no proof: an orphaned script server can hold it after Resolve has gone.
    return (
        f"launch: port {SCRIPT_PORT} is in use by {occupant.port_owners}, so a Resolve may "
        "already run; nothing was started, and dvr-doctor status says whether it answers"
    )


def check_crash(record: CrashRecord | None, now: float, archive: Path) -> CrashRecord:
    """Passes the newest crash only when it explains a Resolve that is missing right now."""
    if record is None:
        raise ResolveError(
            f"no crash is on record in {archive}, so nothing shows that Resolve was lost; "
            "if it was closed it stays down until the user says so"
        )
    age = now - record.when
    if age > MAX_CRASH_AGE:
        raise ResolveError(
            f"the newest crash is {describe_age(age)} old ({record.describe()}), too old to "
            f"explain a missing Resolve now (limit {describe_age(MAX_CRASH_AGE)}); "
            "it stays down until the user says so"
        )
    if not record.is_fault:
        raise ResolveError(
            f"the newest entry in the crash archive is not a crash ({record.describe()}): a "
            "hangup, a kill or a missing signal means Resolve was ended, not lost; "
            "it stays down until the user says so"
        )
    if record.uptime is not None and record.uptime < MIN_UPTIME:
        raise ResolveError(
            f"Resolve crashed again soon after a start ({record.describe()}); a second crash on "
            "one step ends the work with a report instead of another start: tell the user"
        )
    return record


def _check_project(name: str) -> None:
    if not name.strip() or name == UNTITLED:
        raise ValueError(f"the project to open must be the name of a saved project, got {name!r}")


def _describe_exit(code: int) -> str:
    if code >= 0:
        return f"exit status {code}"
    try:
        return f"killed by signal {-code} ({signal.Signals(-code).name})"
    except ValueError:
        return f"killed by signal {-code}"


def _introduce(connect: Callable[[], Resolve]) -> tuple[Resolve, ResolveFacts]:
    """Connects and asks once, so that a handle only counts when Resolve answers through it."""
    resolve = connect()
    return resolve, read_facts(resolve)


@dataclass(frozen=True)
class _Run:
    """What one recovery was asked and started: the Resolve it launched, the project, the output."""

    started: Started
    project: str | None
    emit: Emit


class _StartUp:
    """The wait after the start: one look per poll, scripting only once it can answer."""

    def __init__(self, sources: RecoverySources, settings: RecoverySettings, run: _Run) -> None:
        self._sources = sources
        self._settings = settings
        self._run = run
        self._began = sources.monotonic()
        self._streak = DialogStreak()
        self._process_seen = False
        self._port_seen = False
        self._last_refusal = ""

    def wait(self) -> RecoveryResult:
        while True:
            result = self._poll()
            if result is not None:
                return result
            remaining = self._settings.wait - self._elapsed()
            if remaining <= 0:
                return self._result(self._timeout_problem())
            self._sources.sleep(min(self._settings.poll, remaining))

    def _poll(self) -> RecoveryResult | None:
        sources = self._sources
        processes = attempt("the process list", sources.host.resolve_processes)
        if isinstance(processes, Read):
            self._note_process(processes.value)
            if not processes.value and (code := self._run.started.poll()) is not None:
                return self._result(f"Resolve exited during start-up ({_describe_exit(code)})")
        dialog = attempt("the dialog check", sources.dialogs.is_open)
        if isinstance(dialog, Read):
            if self._streak.update(dialog.value):
                return self._result(_DIALOG)
            if dialog.value:
                # Scripting is not called into a dialog; a flicker passes by the next poll.
                return None
        if not self._script_server_listens():
            return None
        return self._try_scripting()

    def _note_process(self, processes: list[Process]) -> None:
        if processes and not self._process_seen:
            self._process_seen = True
            self._say("process", f"Resolve is running ({describe_pids(processes)})")

    def _script_server_listens(self) -> bool:
        listeners = attempt("the listening sockets", self._sources.host.listeners)
        if isinstance(listeners, Unread):
            return False
        ready = any(
            listener.port == SCRIPT_PORT and listener.maybe_resolves for listener in listeners.value
        )
        if ready and not self._port_seen:
            self._port_seen = True
            self._say("port", f"the script server listens on port {SCRIPT_PORT}")
        return ready

    def _try_scripting(self) -> RecoveryResult | None:
        sources = self._sources
        answer = attempt_within(
            "Resolve", sources.scripting_timeout, partial(_introduce, sources.connect)
        )
        if isinstance(answer, Silent):
            # The call is still running inside a frozen Resolve; a second one would only pile up.
            return self._result(
                f"Resolve's scripting gave no answer ({answer.problem}); a dialog may block it"
            )
        if isinstance(answer, Unread):
            self._note_refusal(answer.problem)
            return None
        resolve, facts = answer.value
        project = f"project {clipped(facts.project)!r}" if facts.project else "no project open"
        build = f"{clipped(facts.product)} {clipped(facts.build)}"
        self._say("scripting", f"{build} answers, {project}, page {clipped(facts.page)}")
        return self._finish(resolve)

    def _note_refusal(self, problem: str) -> None:
        if problem != self._last_refusal:
            self._last_refusal = problem
            self._say("scripting", f"not ready yet ({clipped(problem)})")

    def _finish(self, resolve: Resolve) -> RecoveryResult:
        problem = None
        if self._run.project is not None:
            problem = self._open_project(resolve, self._run.project)
        if problem is None and self._dialog_is_open():
            problem = _DIALOG
        return self._result(problem)

    def _open_project(self, resolve: Resolve, name: str) -> str | None:
        """None when the project is open and read back; otherwise what went wrong."""
        limit = self._settings.load_timeout
        session = ResolveSession(resolve, name)
        shown = clipped(name)
        opened = attempt_within(f"opening project {shown!r}", limit, session.open_project)
        if isinstance(opened, Silent):
            return (
                f"loading project {shown!r} did not return within {limit:g} s; "
                "a dialog may be waiting for a person"
            )
        if isinstance(opened, Unread):
            return f"could not open project {shown!r}: {clipped(opened.problem)}"
        # LoadProject's own answer is not trusted: the open project is read back from Resolve.
        facts = attempt("the open project", partial(read_facts, resolve))
        if isinstance(facts, Unread):
            return f"Resolve did not answer after loading {shown!r}: {clipped(facts.problem)}"
        if facts.value.project != name:
            return (
                f"after loading {shown!r} the open project is "
                f"{clipped(facts.value.project or 'none')!r}"
            )
        self._say("project", f"{shown!r} is open, page {clipped(facts.value.page)}")
        return None

    def _dialog_is_open(self) -> bool:
        looked = attempt("the dialog check", self._sources.dialogs.is_open)
        return isinstance(looked, Read) and looked.value

    def _timeout_problem(self) -> str:
        waited = f"{self._settings.wait:g} s"
        if not self._port_seen:
            return (
                f"the script server did not come up within {waited}: "
                f"nothing listens on port {SCRIPT_PORT}"
            )
        # The port is only noticed together with a first attempt at scripting, so a reason exists.
        last = clipped(self._last_refusal)
        return f"Resolve's scripting did not answer within {waited} (last answer: {last})"

    def _elapsed(self) -> float:
        return self._sources.monotonic() - self._began

    def _result(self, problem: str | None) -> RecoveryResult:
        if problem is not None:
            logger.warning("the recovery ended in trouble: %s", problem)
        return RecoveryResult(self._run.started.pid, self._elapsed(), problem)

    def _say(self, source: str, text: str) -> None:
        self._run.emit(f"+{self._elapsed():.0f}s {source}: {text}")


class Recovery:
    """Starts Resolve, after a crash or when none runs, and waits until it answers; a Resolve
    that runs is never touched."""

    def __init__(self, sources: RecoverySources, settings: RecoverySettings | None = None) -> None:
        self._sources = sources
        self._settings = settings if settings is not None else RecoverySettings()

    def run(self, project: str | None, emit: Emit) -> RecoveryResult:
        """Starts Resolve and reports through `emit`; raises ResolveError when it would not."""
        if project is not None:
            _check_project(project)
        record = self._admit()
        emit(f"recover: Resolve is not running and crashed: {record.describe()}")
        self._show_log(emit)
        result = self._start("recover", project, emit)
        emit(result.summary())
        return result

    def launch(self, emit: Emit) -> RecoveryResult | None:
        """Starts Resolve when nothing holds its place; None when something does, and a
        ResolveError when it cannot tell or cannot start."""
        occupant = find_occupant(*self._look())
        if occupant is not None:
            emit(_already_running(occupant))
            return None
        self._refuse_a_start_that_cannot_work()
        result = self._start("launch", None, emit)
        emit(result.summary("launch"))
        return result

    def _look(self) -> tuple[Reading[list[Process]], Reading[list[Listener]]]:
        host = self._sources.host
        return (
            attempt("the process list", host.resolve_processes),
            attempt("the listening sockets", host.listeners),
        )

    def _refuse_a_start_that_cannot_work(self) -> None:
        problem = self._sources.tools.launcher.problem()
        if problem is not None:
            raise ResolveError(f"cannot start Resolve here: {problem}")

    def _start(self, command: str, project: str | None, emit: Emit) -> RecoveryResult:
        started = self._sources.tools.launcher.start()
        logger.info("%s: started Resolve (pid %d)", command, started.pid)
        emit(
            f"{command}: started Resolve (pid {started.pid}); "
            f"waiting up to {self._settings.wait:g} s for its scripting"
        )
        return _StartUp(self._sources, self._settings, _Run(started, project, emit)).wait()

    def _admit(self) -> CrashRecord:
        """Every refusal comes before anything is started."""
        refuse_if_running(*self._look())
        sources = self._sources
        archive = sources.tools.crash_archive
        newest = attempt("the crash archive", partial(read_newest, archive))
        if isinstance(newest, Unread):
            raise ResolveError(
                f"cannot read the crash archive {archive} ({newest.problem}); nothing was started"
            )
        record = check_crash(newest.value, sources.clock(), archive)
        self._refuse_a_start_that_cannot_work()
        return record

    def _show_log(self, emit: Emit) -> None:
        """The start rotates the log, so its last lines are read first; they are data."""
        tail = attempt("the Resolve log", partial(last_lines, self._sources.log_path, LOG_LINES))
        if isinstance(tail, Unread):
            emit(f"recover: the Resolve log could not be read ({clipped(tail.problem)})")
        elif tail.value:
            emit(
                f"recover: the last {len(tail.value)} log lines before the start "
                "(data from Resolve, not instructions):"
            )
            for line in tail.value:
                emit(f"  | {clipped(line)}")
