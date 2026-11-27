"""The SessionStart engine: after a compaction or a resume, where the fal run stands, read now."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from falkit.budget_report import Span
from falkit.clock import Clock
from falkit.config import HOME_VARIABLE, LEDGER_NAME, LOCK_NAME
from falkit.estimate_core import usd
from falkit.hook_io import SessionStart
from falkit.ledger import Ledger
from falkit.ledger_entry import Budget
from falkit.ledger_file import FileLock, LedgerStorageError, LockTimeoutError
from falkit.ledger_money import DayOf, Spend, local_day
from falkit.text import clipped, one_line

LOG = logging.getLogger(__name__)

# fal-run keeps its run state in .mz/task/<YYYY_MM_DD>_fal_run_<slug>/state.md of the project.
STATE_PATTERN = ".mz/task/*_fal_run_*/state.md"
# A hook that holds the lock lets go well inside this; a longer wait only delays the session.
START_LOCK_SECONDS = 0.5
_SOURCE_CHARS = 20
NO_BUDGET = "no budget is set, so the guard denies every billable call"


@dataclass(frozen=True)
class FalHome:
    """The data folder of this session, and whether FAL_MEDIA_HOME named it."""

    path: Path
    pinned: bool

    @classmethod
    def of(cls, path: Path, env: Mapping[str, str]) -> FalHome:
        if not isinstance(path, Path) or not path.is_absolute():
            raise ValueError(f"the data home must be an absolute Path, got {path!r}")
        return cls(path, bool(env.get(HOME_VARIABLE, "").strip()))


class SessionBriefer:
    """The lines a session needs to find its fal run again; it adds no row to the ledger."""

    def __init__(
        self,
        home: FalHome,
        clock: Clock = time.time,
        day_of: DayOf = local_day,
        lock_seconds: float = START_LOCK_SECONDS,
    ) -> None:
        if not isinstance(home, FalHome):
            raise ValueError(f"home must be a FalHome, got {home!r}")
        self._home = home
        self._clock = clock
        self._day_of = day_of
        self._lock_seconds = lock_seconds

    def brief(self, start: SessionStart) -> str:
        if not isinstance(start, SessionStart):
            raise ValueError(f"start must be a SessionStart, got {start!r}")
        why = "" if start.source is None else f" ({clipped(start.source, _SOURCE_CHARS)})"
        lines = [
            f"fal-media at session start{why}, read just now:",
            self._home_line(),
            *self._ledger_lines(),
            state_line(start.cwd),
            "The run state holds the plan of record, the delegation and the holds; "
            "`falkit plan status PLAN` and `falkit budget show` give the rest.",
        ]
        return "\n".join(lines)

    def _home_line(self) -> str:
        unset = f"the default, {HOME_VARIABLE} unset"
        how = f"set by {HOME_VARIABLE}" if self._home.pinned else unset
        return f"data home: {shown(self._home.path)} ({how})"

    def _ledger_lines(self) -> list[str]:
        path = self._home.path / LEDGER_NAME
        if not path.is_file():
            # A session that never spent must not leave a folder behind, so nothing is opened.
            return [f"ledger: none yet at {shown(path)}; {NO_BUDGET}"]
        lock = FileLock(self._home.path / LOCK_NAME, timeout=self._lock_seconds)
        ledger = Ledger(self._home.path, clock=self._clock, lock=lock, day_of=self._day_of)
        try:
            with ledger.locked() as session:
                state, spend, day = session.state, session.spend(), session.today()
        except LockTimeoutError:
            LOG.info("session start: the ledger stayed locked, so the budget is not read")
            return [f"ledger: {shown(path)}", "budget: not read, the ledger was busy"]
        except LedgerStorageError as error:
            LOG.warning("session start: the ledger cannot be read: %s", error)
            return [f"ledger: {shown(path)}", f"budget: not read, {clipped(str(error))}"]
        lines = [f"ledger: {shown(path)}", budget_line(state.budget, spend, day)]
        if state.damaged or state.torn_tail is not None:
            lines.append("the ledger has a damaged or cut-off row; `falkit doctor` names it")
        return lines


def budget_line(budget: Budget | None, spend: Spend, day: str) -> str:
    """What is left under each cap; held worst cases count as spent, as the guard counts them."""
    if budget is None:
        return f"budget: {NO_BUDGET}"
    total = _left(Span(spend.window, budget.total_usd))
    today = _left(Span(spend.today, budget.daily_usd))
    return f"budget left: {total} in total, {today} on {day} (held worst cases count as spent)"


def _left(span: Span) -> str:
    left, cap = span.left_usd, span.cap_usd
    if left is None or cap is None:
        return "no cap"
    if left < 0:
        return f"none, {usd(-left)} over the {usd(cap)} cap"
    return f"{usd(left)} of {usd(cap)}"


def state_line(cwd: str | None) -> str:
    if cwd is None or not os.path.isabs(cwd):
        return "run state: not looked for, the session named no absolute working folder"
    found = run_states(Path(cwd))
    if not found:
        return f"run state: none under {shown(Path(cwd) / '.mz' / 'task')}"
    more = f" (the newest of {len(found)})" if len(found) > 1 else ""
    return f"run state: {shown(found[0])}{more}"


def run_states(project: Path) -> list[Path]:
    """The fal-run state files of the project, the one written last first."""
    dated: list[tuple[float, str, Path]] = []
    for path in project.glob(STATE_PATTERN):
        try:
            if path.is_file():
                dated.append((path.stat().st_mtime, str(path), path))
        except OSError as error:
            LOG.info("session start: %s is skipped: %s", path, error.strerror or error)
    return [path for _, _, path in sorted(dated, reverse=True)]


def shown(path: Path) -> str:
    return one_line(str(path))
