"""What the ffmpeg readers share: a process read through a pipe while it runs, a time limit on
each read, and the end of what ffmpeg said when it stopped."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import IO, Protocol

from dvrkit.commands import REASON_LINES


class Spawned(Protocol):
    """An ffmpeg that was started and whose output is read while it runs."""

    @property
    def stdout(self) -> IO[bytes] | None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


class Countdown(Protocol):
    def start(self) -> None: ...

    def cancel(self) -> None: ...


Spawn = Callable[..., AbstractContextManager[Spawned]]
Timers = Callable[[float, Callable[[], None]], Countdown]


@contextmanager
def kill_after(process: Spawned, seconds: float, timer: Timers) -> Iterator[threading.Event]:
    """Ends the process if the block outlasts `seconds`; the event tells whether it did."""
    expired = threading.Event()

    def stop() -> None:
        # The flag goes up first: the reader wakes as soon as the kill closes the stream.
        expired.set()
        process.kill()

    countdown = timer(seconds, stop)
    countdown.start()
    try:
        yield expired
    finally:
        countdown.cancel()


def complaint(complaints: IO[bytes]) -> str:
    """The last lines ffmpeg wrote to its complaint file; a corrupt file can make it write
    thousands. Empty when it wrote nothing."""
    complaints.seek(0)
    text = complaints.read().decode("utf-8", errors="replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " | ".join(lines[-REASON_LINES:])
