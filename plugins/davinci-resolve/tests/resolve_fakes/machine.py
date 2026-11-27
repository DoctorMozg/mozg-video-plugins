"""A machine on which Resolve can be started, for the recovery tests."""

from __future__ import annotations

from collections.abc import Callable

from dvrkit.host import Listener, Process

from resolve_fakes.host import HEALTHY_LISTENERS, FakeHost

RESOLVE_ARGS = "/opt/resolve/bin/resolve"


class FakeMachine(FakeHost):
    """Resolve is absent until `start`; then its process shows at once and its script server later.

    The delay is what was measured: about 8 s from the start to the first answer on port 1144.
    """

    def __init__(
        self, now: Callable[[], float], *, ready_after: float = 8.0, pid: int = 4242
    ) -> None:
        super().__init__(processes=[], listeners=[])
        self._now = now
        self.ready_after = ready_after
        self.pid = pid
        self.started_at: float | None = None
        # Set to make the process go away this many seconds after the start.
        self.dies_after: float | None = None
        self.exit_code = -11
        # The process runs, yet `ps` does not show it as the GUI (an install path with a space).
        self.hidden = False
        self.process_error: Exception | None = None
        self.listener_error: Exception | None = None
        self.script_owners: tuple[str, ...] = ("fuscript",)

    def start(self) -> None:
        self.started_at = self._now()

    def alive(self) -> bool:
        if self.started_at is None:
            return False
        return self.dies_after is None or self._now() < self.started_at + self.dies_after

    def resolve_processes(self) -> list[Process]:
        if self.process_error is not None:
            raise self.process_error
        return [Process(self.pid, RESOLVE_ARGS)] if self.alive() and not self.hidden else []

    def listeners(self) -> list[Listener]:
        if self.listener_error is not None:
            raise self.listener_error
        if self.started_at is None or not self.alive():
            return []
        if self._now() < self.started_at + self.ready_after:
            return []
        return [
            Listener(
                item.address, item.port, self.script_owners if item.port == 1144 else item.owners
            )
            for item in HEALTHY_LISTENERS
        ]


class FakeStarted:
    """The handle of a started Resolve; `poll` reports the exit status once the machine lost it."""

    def __init__(self, machine: FakeMachine, forced_poll: int | None = None) -> None:
        self._machine = machine
        self._forced_poll = forced_poll

    @property
    def pid(self) -> int:
        return self._machine.pid

    def poll(self) -> int | None:
        if self._forced_poll is not None:
            return self._forced_poll
        return None if self._machine.alive() else self._machine.exit_code


class FakeLauncher:
    """Counts the starts, and starts the fake machine; can also say it cannot or fail to."""

    def __init__(
        self,
        machine: FakeMachine,
        *,
        problem: str | None = None,
        error: Exception | None = None,
        forced_poll: int | None = None,
        on_start: Callable[[], None] | None = None,
    ) -> None:
        self._machine = machine
        self._problem = problem
        self._error = error
        self._forced_poll = forced_poll
        self._on_start = on_start
        self.starts = 0

    def problem(self) -> str | None:
        return self._problem

    def start(self) -> FakeStarted:
        if self._error is not None:
            raise self._error
        self.starts += 1
        if self._on_start is not None:
            self._on_start()
        self._machine.start()
        return FakeStarted(self._machine, self._forced_poll)
