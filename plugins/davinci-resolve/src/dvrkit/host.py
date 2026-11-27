"""What the machine says about Resolve: its process, open ports, free disk and helper tools."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

from dvrkit.commands import CommandError, Runner, run_text

logger = logging.getLogger(__name__)

PROCESS_LISTING = ("ps", "-eo", "pid=,args=")
PORT_LISTING = ("ss", "-ltnpH")
# The GUI is the one process whose program is <install>/bin/resolve; its sibling ResolveMCP, the
# script server fuscript and systemd-resolved all have "resolve" somewhere in their names.
GUI_PROGRAM = ("bin", "resolve")
# Process names as ss prints them: the script server, and the GUI's main thread.
RESOLVE_PROCESSES = frozenset({"fuscript", "GUI Thread", "resolve"})

_PROCESS_LINE = re.compile(r"\s*(\d+)\s+(\S.*)")
_OWNER = re.compile(r'\("([^"]*)",pid=\d+')


@dataclass(frozen=True)
class Process:
    pid: int
    args: str


def describe_pids(processes: Sequence[Process]) -> str:
    """How a message names processes: `pid 4242` or `pid 4242, 4300`, in the order given."""
    if not processes:
        raise ValueError("there are no processes to name")
    return "pid " + ", ".join(str(process.pid) for process in processes)


@dataclass(frozen=True)
class Listener:
    """A listening TCP socket as `ss` prints its local side, with the owners it could name."""

    address: str
    port: int
    owners: tuple[str, ...] = ()

    @property
    def exposed(self) -> bool:
        """True when another machine could connect: anything but a loopback address."""
        host = self.address.split("%")[0].strip("[]").removeprefix("::ffff:")
        return not (host.startswith("127.") or host == "::1")

    @property
    def maybe_resolves(self) -> bool:
        """False only when ss named the owners and none of them is a Resolve process."""
        return not self.owners or any(name in RESOLVE_PROCESSES for name in self.owners)


@dataclass(frozen=True)
class Tool:
    name: str
    path: Path
    version: str | None


class Host(Protocol):
    """The machine facts the doctor needs; tests answer them without a machine."""

    def resolve_processes(self) -> list[Process]:
        """The Resolve GUI processes; an empty list means none was found by name."""
        ...

    def listeners(self) -> list[Listener]:
        """Every listening TCP socket on the machine."""
        ...

    def free_bytes(self, path: Path) -> int:
        """Free space on the volume that holds `path`."""
        ...

    def tool(self, name: str, version_flag: str | None = None) -> Tool | None:
        """The program on PATH with its first version line when a flag is given; None if absent."""
        ...


def parse_processes(text: str) -> list[Process]:
    """Reads `ps -eo pid=,args=`; a line without a numeric pid is skipped."""
    found = []
    for line in text.splitlines():
        match = _PROCESS_LINE.match(line)
        if match:
            found.append(Process(int(match.group(1)), match.group(2).strip()))
    return found


def is_resolve_gui(process: Process) -> bool:
    """True for the process started from `<install>/bin/resolve`, with or without arguments."""
    words = process.args.split()
    if not words:
        return False
    # ps joins argv with spaces, so an install path that contains one cannot be told apart.
    program = PurePosixPath(words[0])
    return program.is_absolute() and program.parts[-2:] == GUI_PROGRAM


def parse_listeners(text: str) -> list[Listener]:
    """Reads `ss -ltnpH`: state, queues, local address, peer, owners; other lines are skipped."""
    found = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[0] != "LISTEN":
            continue
        address, _, port = fields[3].rpartition(":")
        if not address or not port.isdigit():
            logger.debug("skipping a listener line that has no address and port: %r", line)
            continue
        # A process name can hold a space ("GUI Thread"), so the owners come from the raw line.
        owners = tuple(dict.fromkeys(_OWNER.findall(line)))
        found.append(Listener(address, int(port), owners))
    return found


class SystemHost:
    """Reads the real machine; the program runner, `which` and disk usage can be replaced."""

    def __init__(
        self,
        run: Runner = subprocess.run,
        which: Callable[[str], str | None] = shutil.which,
        disk_usage: Callable[[Path], tuple[int, int, int]] = shutil.disk_usage,
    ) -> None:
        self._run = run
        self._which = which
        self._disk_usage = disk_usage

    def resolve_processes(self) -> list[Process]:
        processes = parse_processes(run_text(PROCESS_LISTING, run=self._run))
        return [process for process in processes if is_resolve_gui(process)]

    def listeners(self) -> list[Listener]:
        return parse_listeners(run_text(PORT_LISTING, run=self._run))

    def free_bytes(self, path: Path) -> int:
        """Free space on the volume that holds `path`, or the nearest parent that exists."""
        nearest = next((folder for folder in (path, *path.parents) if folder.exists()), path)
        return self._disk_usage(nearest)[2]

    def tool(self, name: str, version_flag: str | None = None) -> Tool | None:
        """The program on PATH and, when a flag is given, the first line it prints for it."""
        located = self._which(name)
        if located is None:
            return None
        version = None
        if version_flag is not None:
            try:
                version = run_text((located, version_flag), run=self._run).splitlines()[0].strip()
            except (CommandError, IndexError) as error:
                logger.warning("cannot read the version of %s: %s", name, error)
        return Tool(name, Path(located), version or None)
