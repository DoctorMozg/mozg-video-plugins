"""One doctor visit: read every source once, then let the judges turn the readings into a report."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.backup_gate import BackupGate, BackupStatus, Clock
from dvrkit.build_probe import BuildView, classify
from dvrkit.checks_machine import (
    judge_dialog,
    judge_disk,
    judge_ports,
    judge_process,
    judge_tools,
)
from dvrkit.checks_packages import (
    ModelLook,
    PackageLook,
    fetch_model,
    judge_packages,
    judge_weights,
    look_packages,
    look_weights,
)
from dvrkit.checks_resolve import (
    NEEDS_CONFIG,
    judge_backup,
    judge_build,
    judge_config,
    judge_project,
    judge_render_roots,
    judge_scripting,
)
from dvrkit.dialogs import DialogProbe, X11DialogProbe
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.host import Host, Listener, Process, SystemHost, Tool
from dvrkit.logtail import LogTail, default_log_path
from dvrkit.readings import (
    Read,
    Reading,
    ResolveFacts,
    Unread,
    attempt,
    attempt_within,
    read_facts,
    value_of,
)
from dvrkit.recover import Recovery, RecoveryResult, RecoverySources, RecoveryTools
from dvrkit.report import Check, Level, Report
from dvrkit.session import connect_resolve
from dvrkit.traps import Trap, load_traps
from dvrkit.watch import Emit, Outcome, Sleep, Watcher, WatchSettings, WatchSources

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

logger = logging.getLogger(__name__)

# A healthy Resolve answers in milliseconds, so a call this slow is frozen, not busy.
SCRIPTING_TIMEOUT = 15.0
# The tools whose version decides something get a flag; the rest only have to be on PATH.
TOOLS = (
    ("ffmpeg", "-version"),
    ("ffprobe", "-version"),
    ("claude", "--version"),
    ("xwininfo", None),
    ("jq", None),
)
# What must hold before any project is chosen; the project, build and backup checks come later.
# Packages and weights matter to the file tools, never to a Resolve write, so they stay out.
PREFLIGHT_CHECKS = frozenset(
    {"process", "ports", "dialog", "scripting", "config", "render-roots", "disk", "tools"}
)


@dataclass(frozen=True)
class Probes:
    """Every source of a visit, passed in so tests need neither a machine nor a Resolve."""

    host: Host
    dialogs: DialogProbe
    connect: Callable[[], Resolve]
    config: Callable[[], GuardConfig]
    ledger: Callable[[], tuple[Trap, ...]]
    log_path: Path
    recovery: RecoveryTools
    packages: Callable[[], tuple[PackageLook, ...]]
    weights: Callable[[], tuple[ModelLook, ...]]
    fetch: Callable[[str], Path]
    clock: Clock = time.time
    scripting_timeout: float = SCRIPTING_TIMEOUT
    # A watch measures its length on the monotonic clock, which a changed system time cannot skew.
    monotonic: Clock = time.monotonic
    sleep: Sleep = time.sleep

    @classmethod
    def system(cls) -> Probes:
        return cls(
            host=SystemHost(),
            dialogs=X11DialogProbe(),
            connect=connect_resolve,
            config=load_config,
            ledger=load_traps,
            log_path=default_log_path(),
            recovery=RecoveryTools.system(),
            packages=look_packages,
            weights=look_weights,
            fetch=fetch_model,
        )


@dataclass(frozen=True)
class Visit:
    """What one visit read; every field is a reading, so one failed source hides no other."""

    processes: Reading[list[Process]]
    listeners: Reading[list[Listener]]
    dialog: Reading[bool]
    facts: Reading[ResolveFacts]
    config: Reading[GuardConfig]
    ledger: Reading[tuple[Trap, ...]]
    backup: Reading[BackupStatus]
    free: Mapping[Path, Reading[int]]
    tools: Reading[Mapping[str, Tool | None]]
    packages: Reading[tuple[PackageLook, ...]]
    weights: Reading[tuple[ModelLook, ...]]


class Doctor:
    """Reads the machine and Resolve, then reports; only `recover` and `launch` change anything:
    they start Resolve, after a crash or when none runs. `fetch` writes into the weights cache."""

    def __init__(self, probes: Probes) -> None:
        self._probes = probes

    def visit(self) -> Visit:
        probes = self._probes
        dialog = attempt("the dialog check", probes.dialogs.is_open)
        config = attempt("the guard config", probes.config)
        return Visit(
            processes=attempt("the process list", probes.host.resolve_processes),
            listeners=attempt("the listening sockets", probes.host.listeners),
            dialog=dialog,
            facts=self._read_resolve(dialog),
            config=config,
            ledger=attempt("the traps ledger", probes.ledger),
            backup=self._backup_status(config),
            free=self._free_space(config),
            tools=attempt("the helper tools", self._look_for_tools),
            packages=attempt("the declared packages", probes.packages),
            weights=attempt("the weights cache", probes.weights),
        )

    def status(self) -> Report:
        return Report("status", judge_visit(self.visit()))

    def preflight(self) -> Report:
        checks = judge_visit(self.visit())
        return Report("preflight", tuple(c for c in checks if c.name in PREFLIGHT_CHECKS))

    def build_view(self, build: str | None = None) -> BuildView:
        """The ledger sorted for one build; without a number Resolve is asked for its own."""
        traps = self._probes.ledger()
        if build is None:
            dialog = attempt("the dialog check", self._probes.dialogs.is_open)
            facts = self._read_resolve(dialog)
            if isinstance(facts, Unread):
                raise ResolveError(f"cannot learn the build from Resolve ({facts.problem})")
            build = facts.value.build
        return classify(traps, build)

    def weights(self) -> tuple[ModelLook, ...]:
        """The pinned models and the sizes of their files in the cache; nothing is hashed."""
        return self._probes.weights()

    def fetch(self, name: str) -> Path:
        """Fetches the missing files of one pinned model, the only write besides a start."""
        return self._probes.fetch(name)

    def watch(self, settings: WatchSettings, emit: Emit) -> Outcome:
        """Follows Resolve for the time asked and reports through `emit`; it never dismisses."""
        probes = self._probes
        log = LogTail(probes.log_path)
        sources = WatchSources(probes.host, probes.dialogs, log, probes.monotonic, probes.sleep)
        return Watcher(sources, emit).run(settings)

    def recover(self, project: str | None, emit: Emit) -> RecoveryResult:
        """Starts Resolve after a crash and reports through `emit`; a running one is left alone."""
        return Recovery(self._recovery_sources()).run(project, emit)

    def launch(self, emit: Emit) -> RecoveryResult | None:
        """Starts Resolve when none runs and reports through `emit`; None when one already runs."""
        return Recovery(self._recovery_sources()).launch(emit)

    def _recovery_sources(self) -> RecoverySources:
        probes = self._probes
        return RecoverySources(
            host=probes.host,
            dialogs=probes.dialogs,
            connect=probes.connect,
            tools=probes.recovery,
            log_path=probes.log_path,
            clock=probes.clock,
            monotonic=probes.monotonic,
            sleep=probes.sleep,
            scripting_timeout=probes.scripting_timeout,
        )

    def _read_resolve(self, dialog: Reading[bool]) -> Reading[ResolveFacts]:
        """Resolve is asked only when no dialog is known to be open, since a dialog blocks calls."""
        if isinstance(dialog, Read) and dialog.value:
            logger.warning("a blocking dialog is open; Resolve's scripting is not called")
            return Unread("not tried: a blocking dialog is open")
        probes = self._probes
        return attempt_within(
            "Resolve", probes.scripting_timeout, lambda: read_facts(probes.connect())
        )

    def _backup_status(self, config: Reading[GuardConfig]) -> Reading[BackupStatus]:
        if isinstance(config, Unread):
            return Unread(NEEDS_CONFIG)
        settings = config.value
        clock = self._probes.clock
        return attempt(
            "the backup folder",
            lambda: BackupGate(settings.backup_dir, settings.backup_max_age, clock).status(),
        )

    def _free_space(self, config: Reading[GuardConfig]) -> dict[Path, Reading[int]]:
        """Space where the tools write: the backup folder and every render root."""
        if isinstance(config, Unread):
            return {}
        settings = config.value
        folders = dict.fromkeys((settings.backup_dir, *settings.render_roots))
        free_bytes = self._probes.host.free_bytes
        return {
            folder: attempt(f"the free space of {folder}", partial(free_bytes, folder))
            for folder in folders
        }

    def _look_for_tools(self) -> dict[str, Tool | None]:
        return {name: self._probes.host.tool(name, flag) for name, flag in TOOLS}


def judge_visit(visit: Visit) -> tuple[Check, ...]:
    """Every check in report order; pure, so any mix of readings can be tried without a machine."""
    facts = value_of(visit.facts)
    config = value_of(visit.config)
    answers = facts is not None
    running = answers or bool(value_of(visit.processes))
    return (
        judge_process(visit.processes, answers),
        judge_ports(visit.listeners, running),
        judge_dialog(visit.dialog),
        judge_scripting(visit.facts, bool(value_of(visit.dialog))),
        judge_project(facts),
        judge_build(facts, visit.ledger),
        judge_config(visit.config),
        judge_render_roots(config, facts),
        _backup_check(config, visit.backup),
        judge_disk(visit.free),
        _tools_check(visit.tools),
        judge_packages(visit.packages),
        judge_weights(visit.weights),
    )


def _backup_check(config: GuardConfig | None, backup: Reading[BackupStatus]) -> Check:
    # With a readable config a failed look is its own problem, not a missing config.
    if config is not None and isinstance(backup, Unread):
        return Check("backup", Level.WARN, f"could not look at the backups: {backup.problem}")
    return judge_backup(config, value_of(backup))


def _tools_check(tools: Reading[Mapping[str, Tool | None]]) -> Check:
    if isinstance(tools, Unread):
        return Check("tools", Level.WARN, f"could not look for the helper tools: {tools.problem}")
    return judge_tools(tools.value)
