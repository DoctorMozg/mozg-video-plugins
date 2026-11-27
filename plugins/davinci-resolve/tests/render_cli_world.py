"""The dvr-render command line over the fake Resolve: sources, captured streams, one call."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from conftest import NOW, ScriptedProbe
from dvrkit.dialogs import DialogProbe
from dvrkit.render_cli import RenderSources, build_parser, execute
from dvrkit.sizes import GIB
from render_live import Live, ProbeStub
from render_run_world import GOOD_FACTS


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str

    @property
    def json(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.out)
        return loaded

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()


@dataclass
class Cli:
    """A command line whose Resolve, disk, tools and clock are the fakes of the test."""

    live: Live
    sources: RenderSources
    probe: ProbeStub
    dialogs: DialogProbe
    ended: list[str] = field(default_factory=list)

    def __call__(self, *argv: str) -> Result:
        args = build_parser().parse_args(list(argv))
        out, err = io.StringIO(), io.StringIO()
        code = execute(args, self.sources, out, err)
        return Result(code, out.getvalue(), err.getvalue())

    def with_sources(self, **changes: Any) -> Cli:  # noqa: ANN401
        return replace(self, sources=replace(self.sources, **changes))


def build_cli(
    live: Live, dialogs: DialogProbe | None = None, on_end: Callable[[], None] | None = None
) -> Cli:
    """`on_end` runs after the end of the script is noted, e.g. to free a call that waits."""
    seen = dialogs if dialogs is not None else ScriptedProbe()
    probe = ProbeStub(GOOD_FACTS)
    ended: list[str] = []

    def end() -> None:
        ended.append("ended")
        if on_end is not None:
            on_end()

    sources = RenderSources(
        connect=lambda: live.api,
        dialogs=seen,
        config=lambda: live.config,
        free_bytes=lambda folder: 100 * GIB,
        probe=probe,
        which=lambda program: f"/usr/bin/{program}",
        clock=lambda: NOW,
        end=end,
        read_limit_s=5.0,
        watch_s=0.01,
    )
    return Cli(live, sources, probe, seen, ended)


def job_args(
    cli: Cli, timeline: str = "cut", name: str = "m", folder: Path | None = None
) -> tuple[str, ...]:
    return (timeline, "--name", name, "--dir", str(folder or cli.live.renders))


def report_of(cli: Cli, name: str = "m") -> dict[str, Any]:
    path = cli.live.renders / f"{name}.mov.render.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def finding_codes(document: dict[str, Any]) -> list[str]:
    return [finding["code"] for finding in document["findings"]]
