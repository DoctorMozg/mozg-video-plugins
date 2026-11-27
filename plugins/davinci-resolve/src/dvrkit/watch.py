"""Watches a running Resolve for a stuck dialog, a vanished process and new warnings in its log."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import ClassVar, NamedTuple

from dvrkit.backup_gate import Clock
from dvrkit.dialogs import DialogProbe, DialogStreak
from dvrkit.errors import ResolveError
from dvrkit.host import Host, Process
from dvrkit.logtail import LogEntry, LogRead, LogTail, collapse, parse_log_line
from dvrkit.readings import Reading, Unread, attempt
from dvrkit.report import clipped

logger = logging.getLogger(__name__)

Emit = Callable[[str], None]
Sleep = Callable[[float], None]

DEFAULT_SECONDS = 60.0
MIN_SECONDS = 1.0
# The wrapper script's time limit for a watch is built on this ceiling.
MAX_SECONDS = 3600.0
DEFAULT_POLL = 1.0
# Every poll starts two programs, so a floor keeps a watch from becoming load of its own.
MIN_POLL = 0.5
MAX_POLL = 60.0
# A runaway log must not flood whoever reads the output; the rest is only counted.
MAX_LOG_LINES = 40


@dataclass(frozen=True)
class WatchSettings:
    seconds: float = DEFAULT_SECONDS
    poll: float = DEFAULT_POLL
    until_trouble: bool = False

    def __post_init__(self) -> None:
        if not MIN_SECONDS <= self.seconds <= MAX_SECONDS:
            raise ValueError(
                f"seconds must be between {MIN_SECONDS:g} and {MAX_SECONDS:g}, got {self.seconds!r}"
            )
        if not MIN_POLL <= self.poll <= MAX_POLL:
            raise ValueError(
                f"poll must be between {MIN_POLL:g} and {MAX_POLL:g} seconds, got {self.poll!r}"
            )


@dataclass(frozen=True)
class WatchSources:
    """Everything a watch reads or waits on, passed in so that tests need no machine and no time."""

    host: Host
    dialogs: DialogProbe
    log: LogTail
    monotonic: Clock
    sleep: Sleep


@dataclass(frozen=True)
class Outcome:
    elapsed: float
    dialogs: int
    dialog_stuck: bool
    resolve_lost: bool
    dialog_check_failing: bool
    log_lines: int
    log_hidden: int
    interrupted: bool = False

    @property
    def troubles(self) -> tuple[str, ...]:
        found = {
            "a dialog stayed open": self.dialog_stuck,
            "Resolve went away": self.resolve_lost,
            "the dialog check was failing at the end": self.dialog_check_failing,
        }
        return tuple(trouble for trouble, happened in found.items() if happened)

    @property
    def exit_code(self) -> int:
        return 1 if self.troubles else 0

    def summary(self) -> str:
        ended = "interrupted" if self.interrupted else "ended"
        verdict = f"TROUBLE ({'; '.join(self.troubles)})" if self.troubles else "no trouble"
        hidden = f" ({self.log_hidden} not shown)" if self.log_hidden else ""
        return (
            f"watch: {ended} after {self.elapsed:.0f} s, {verdict}; "
            f"dialogs seen: {self.dialogs}, log lines: {self.log_lines}{hidden}"
        )


@dataclass(frozen=True)
class Event:
    source: str
    text: str


class _Sight:
    """One source read on every poll; being unable to read it is reported once, not every poll."""

    source: ClassVar[str]

    def __init__(self) -> None:
        self.blind = False

    def _notice(self, reading: Reading[object]) -> list[Event]:
        if isinstance(reading, Unread):
            if self.blind:
                return []
            self.blind = True
            return [Event(self.source, f"cannot look ({reading.problem}); the watch goes on")]
        if not self.blind:
            return []
        self.blind = False
        return [Event(self.source, "can be read again")]


class DialogSight(_Sight):
    """Follows each dialog from the poll that first sees it to the one that no longer does."""

    source = "dialog"

    def __init__(self) -> None:
        super().__init__()
        self._streak = DialogStreak()
        self._since: float | None = None
        self._stuck_reported = False
        self.seen = 0
        self.ever_stuck = False

    def see(self, reading: Reading[bool], elapsed: float) -> list[Event]:
        events = self._notice(reading)
        if isinstance(reading, Unread):
            # A poll that could not look neither counts toward "stuck" nor ends the streak.
            return events
        if reading.value:
            return events + self._open(elapsed)
        return events + self._closed(elapsed)

    def _open(self, elapsed: float) -> list[Event]:
        events = []
        if self._since is None:
            self._since = elapsed
            self.seen += 1
            events.append(Event(self.source, "a blocking dialog is open"))
        if self._streak.update(True) and not self._stuck_reported:
            self._stuck_reported = self.ever_stuck = True
            events.append(
                Event(
                    self.source,
                    f"still open after {self._streak.seen} polls: scripting calls stay frozen "
                    "until a person dismisses it",
                )
            )
        return events

    def _closed(self, elapsed: float) -> list[Event]:
        self._streak.update(False)
        self._stuck_reported = False
        if self._since is None:
            return []
        lasted = elapsed - self._since
        self._since = None
        return [Event(self.source, f"closed after {lasted:.0f} s")]


class ProcessSight(_Sight):
    """Follows the Resolve process: it starts, it goes away, or it is started again."""

    source = "process"

    def __init__(self) -> None:
        super().__init__()
        self._pids: frozenset[int] | None = None
        self.lost = False

    def see(self, reading: Reading[list[Process]]) -> list[Event]:
        events = self._notice(reading)
        if isinstance(reading, Unread):
            return events
        now = frozenset(process.pid for process in reading.value)
        before, self._pids = self._pids, now
        if before is None:
            text = f"Resolve is running ({_pids(now)})" if now else "Resolve is not running"
            return [*events, Event(self.source, text)]
        gone, new = before - now, now - before
        if gone:
            self.lost = True
            if new:
                text = f"Resolve was started again ({_pids(gone)}, now {_pids(new)})"
            else:
                text = (
                    f"Resolve is gone (was {_pids(gone)}); run dvr-doctor status, "
                    "and recover if it crashed"
                )
            return [*events, Event(self.source, text)]
        if new:
            return [*events, Event(self.source, f"Resolve started ({_pids(new)})")]
        return events


class LogSight(_Sight):
    """Turns new log lines into events: only news, repeats merged, and no more than a limit."""

    source = "log"

    def __init__(self) -> None:
        super().__init__()
        self._shown = 0
        self.lines = 0
        self.hidden = 0

    def see(self, reading: Reading[LogRead]) -> list[Event]:
        events = self._notice(reading)
        if isinstance(reading, Unread):
            return events
        if reading.value.replaced:
            events.append(Event(self.source, "a new log file started: Resolve was started again"))
        parsed = (parse_log_line(line) for line in reading.value.lines)
        news = (entry for entry in parsed if entry is not None and entry.notable)
        for entry, count in collapse(news):
            events.extend(self._show(entry, count))
        return events

    def _show(self, entry: LogEntry, count: int) -> list[Event]:
        self.lines += count
        if self._shown >= MAX_LOG_LINES:
            first_dropped = self.hidden == 0
            self.hidden += count
            note = f"{MAX_LOG_LINES} lines shown; the rest are only counted"
            return [Event(self.source, note)] if first_dropped else []
        self._shown += 1
        repeats = f" (x{count})" if count > 1 else ""
        text = f"{entry.level} {entry.module}: {clipped(entry.message)}{repeats}"
        return [Event(self.source, text)]


class Looks(NamedTuple):
    dialog: Reading[bool]
    processes: Reading[list[Process]]
    log: Reading[LogRead]


class Watcher:
    """Reads the dialog check, the process list and the log once per poll and reports changes."""

    def __init__(self, sources: WatchSources, emit: Emit) -> None:
        self._sources = sources
        self._emit = emit
        self._dialog = DialogSight()
        self._process = ProcessSight()
        self._log = LogSight()

    def run(self, settings: WatchSettings) -> Outcome:
        """Polls until the time is up, or the first trouble if asked; raises if it cannot see."""
        sources = self._sources
        started = sources.monotonic()
        looks = self._look()
        if isinstance(looks.dialog, Unread):
            # Without the dialog check the watch would only look quiet, which is worse than none.
            raise ResolveError(
                f"the watch did not start, because without the dialog check it would only "
                f"look quiet: {looks.dialog.problem}"
            )
        logger.info("watching for %g s, every %g s", settings.seconds, settings.poll)
        self._emit(self._header(settings))
        elapsed = 0.0
        interrupted = False
        try:
            while True:
                elapsed = sources.monotonic() - started
                self._announce(looks, elapsed)
                remaining = settings.seconds - elapsed
                if remaining <= 0 or (settings.until_trouble and self._in_trouble):
                    break
                sources.sleep(min(settings.poll, remaining))
                looks = self._look()
        except KeyboardInterrupt:
            interrupted = True
        outcome = self._outcome(elapsed, interrupted)
        if outcome.troubles:
            logger.warning("the watch found trouble: %s", "; ".join(outcome.troubles))
        self._emit(outcome.summary())
        return outcome

    @property
    def _in_trouble(self) -> bool:
        """What ends a watch asked to stop at the first trouble; a blind poll may still pass."""
        return self._dialog.ever_stuck or self._process.lost

    def _look(self) -> Looks:
        sources = self._sources
        return Looks(
            dialog=attempt("the dialog check", sources.dialogs.is_open),
            processes=attempt("the process list", sources.host.resolve_processes),
            log=attempt("the log", sources.log.read),
        )

    def _announce(self, looks: Looks, elapsed: float) -> None:
        events = [
            *self._dialog.see(looks.dialog, elapsed),
            *self._process.see(looks.processes),
            *self._log.see(looks.log),
        ]
        for event in events:
            self._emit(f"+{elapsed:.0f}s {event.source}: {event.text}")

    def _outcome(self, elapsed: float, interrupted: bool) -> Outcome:
        return Outcome(
            elapsed=elapsed,
            dialogs=self._dialog.seen,
            dialog_stuck=self._dialog.ever_stuck,
            resolve_lost=self._process.lost,
            dialog_check_failing=self._dialog.blind,
            log_lines=self._log.lines,
            log_hidden=self._log.hidden,
            interrupted=interrupted,
        )

    @staticmethod
    def _header(settings: WatchSettings) -> str:
        stop = "; stops at the first trouble" if settings.until_trouble else ""
        return f"watch: up to {settings.seconds:g} s, every {settings.poll:g} s{stop}"


def _pids(pids: Iterable[int]) -> str:
    return "pid " + ", ".join(str(pid) for pid in sorted(pids))
