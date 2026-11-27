"""Looks for Resolve's blocking message boxes; one freezes every scripting call until dismissed."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Protocol

from dvrkit.commands import CommandError, Runner, run_text
from dvrkit.errors import ResolveError
from dvrkit.validate import require_positive

logger = logging.getLogger(__name__)

# Resolve's blocking dialogs are windows of class "Message" in the X window tree.
DIALOG_WINDOW = '"Message": ("resolve" "resolve")'
WINDOW_LISTING = ("xwininfo", "-root", "-tree")
LISTING_TIMEOUT = 5.0
# One sighting can be a flicker; a dialog seen this many polls in a row is stuck.
STUCK_AFTER_POLLS = 3
STUCK_EXIT_CODE = 86


class DialogProbe(Protocol):
    def is_open(self) -> bool:
        """True while a blocking dialog is up; ResolveError when the windows cannot be listed."""
        ...


class X11DialogProbe:
    """Asks the X server for its window tree, so it needs DISPLAY and the xwininfo tool."""

    def __init__(
        self,
        listing: Sequence[str] = WINDOW_LISTING,
        timeout: float = LISTING_TIMEOUT,
        run: Runner = subprocess.run,
    ) -> None:
        if not listing:
            raise ValueError("the window listing command must not be empty")
        require_positive(timeout, "timeout")
        self._listing = tuple(listing)
        self._timeout = timeout
        self._run = run

    def is_open(self) -> bool:
        return DIALOG_WINDOW in self._windows()

    def _windows(self) -> str:
        try:
            return run_text(self._listing, self._timeout, self._run)
        except CommandError as error:
            # "No dialog" must never mean "could not look", or a blocked call would hang for good.
            hint = "; is DISPLAY set?" if error.ran else ""
            raise ResolveError(f"cannot look for dialogs: {error}{hint}") from error


class DialogStreak:
    """Counts the polls in a row that saw a dialog; one poll without it starts the count over."""

    def __init__(self, limit: int = STUCK_AFTER_POLLS) -> None:
        if limit < 1:
            raise ValueError(f"limit must be at least 1, got {limit}")
        self._limit = limit
        self.seen = 0

    def update(self, dialog_open: bool) -> bool:
        """Records one poll; True once the dialog has been up for `limit` polls in a row."""
        self.seen = self.seen + 1 if dialog_open else 0
        return self.seen >= self._limit


def end_script() -> None:
    """Ends this script and leaves Resolve alone: a blocked call would never return anyway."""
    os._exit(STUCK_EXIT_CODE)


@contextmanager
def dialog_watchdog(
    probe: DialogProbe,
    poll_s: float = 1.0,
    on_stuck: Callable[[], None] = end_script,
) -> Iterator[None]:
    """Watches from a thread and calls `on_stuck` when a dialog stays open."""
    require_positive(poll_s, "poll_s")
    # A watch that cannot see must not start, or it would only look quiet.
    probe.is_open()
    stop = threading.Event()

    def watch() -> None:
        streak = DialogStreak()
        check_failing = False
        while not stop.wait(poll_s):
            # A dead watchdog looks like a quiet one: log the first failed look, keep watching.
            try:
                dialog_open = probe.is_open()
            except Exception:
                if not check_failing:
                    logger.exception("the dialog check failed; the watch continues")
                check_failing = True
                continue
            check_failing = False
            if streak.update(dialog_open):
                logger.error(
                    "a dialog has been open in Resolve for %d polls: dismiss it and rerun",
                    streak.seen,
                )
                on_stuck()
                return

    thread = threading.Thread(target=watch, daemon=True, name="dialog-watchdog")
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=poll_s * 2)
