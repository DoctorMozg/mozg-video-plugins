"""A stand-in for the machine the doctor looks at: processes, sockets, disk and helper tools."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from dvrkit.host import Listener, Process, Tool
from dvrkit.sizes import GIB


def tool(name: str, version: str | None = None) -> Tool:
    return Tool(name, Path("/usr/bin") / name, version)


HEALTHY_PROCESSES = [Process(4242, "/opt/resolve/bin/resolve")]
HEALTHY_LISTENERS = [
    Listener("127.0.0.1", 1144, ("fuscript",)),
    Listener("127.0.0.1", 15000, ("fuscript",)),
    Listener("127.0.0.1", 49152, ("fuscript", "GUI Thread")),
]
HEALTHY_TOOLS: Mapping[str, Tool | None] = {
    "ffmpeg": tool("ffmpeg", "ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FFmpeg"),
    "ffprobe": tool("ffprobe", "ffprobe version 6.1.1-3ubuntu5 Copyright (c) 2007-2023 the FFmpeg"),
    "claude": tool("claude", "2.1.303 (Claude Code)"),
    "xwininfo": tool("xwininfo"),
    "jq": tool("jq", "jq-1.7"),
}


class FakeHost:
    """Answers from plain values, healthy ones by default; an exception answer is raised."""

    def __init__(
        self,
        processes: list[Process] | Exception | None = None,
        listeners: list[Listener] | Exception | None = None,
        free: Mapping[Path, int | Exception] | None = None,
        tools: Mapping[str, Tool | None] | Exception | None = None,
        default_free: int = 100 * GIB,
    ) -> None:
        self.processes = HEALTHY_PROCESSES if processes is None else processes
        self.socket_list = HEALTHY_LISTENERS if listeners is None else listeners
        self.free = dict(free or {})
        self.tools = HEALTHY_TOOLS if tools is None else tools
        self.default_free = default_free
        self.measured: list[Path] = []
        self.looked_up: list[tuple[str, str | None]] = []

    def resolve_processes(self) -> list[Process]:
        if isinstance(self.processes, Exception):
            raise self.processes
        return list(self.processes)

    def listeners(self) -> list[Listener]:
        if isinstance(self.socket_list, Exception):
            raise self.socket_list
        return list(self.socket_list)

    def free_bytes(self, path: Path) -> int:
        self.measured.append(path)
        answer = self.free.get(path, self.default_free)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def tool(self, name: str, version_flag: str | None = None) -> Tool | None:
        self.looked_up.append((name, version_flag))
        if isinstance(self.tools, Exception):
            raise self.tools
        return self.tools.get(name)


class ScriptedHost(FakeHost):
    """A host whose process list changes from call to call; the last answer repeats."""

    def __init__(self, script: Sequence[list[Process] | Exception]) -> None:
        super().__init__()
        self._script = list(script)
        self.calls = 0

    def resolve_processes(self) -> list[Process]:
        answer = self._script[min(self.calls, len(self._script) - 1)]
        self.calls += 1
        if isinstance(answer, Exception):
            raise answer
        return list(answer)
