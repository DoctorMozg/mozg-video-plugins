"""A stand-in for Resolve and the machine under a plan: a volume, a render root, a backup."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from conftest import NOW
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig
from dvrkit.render_facts import TimelineFacts
from dvrkit.render_plan import Planner, PlanRequest, PlanSources, RenderPlan
from dvrkit.sizes import GIB
from render_docs import timeline_facts

GOOD_SPACE = 100 * GIB


@dataclass
class StubReader:
    """Answers the plan's questions from plain values; a test changes the one it studies."""

    mounted: list[str]
    project: str = "real"
    facts: TimelineFacts = field(default_factory=timeline_facts)
    busy: bool = False

    def project_name(self) -> str:
        return self.project

    def timeline(self, name: str) -> TimelineFacts:
        if name != self.facts.name:
            raise ResolveError(f"timeline {name!r} is not in project {self.project!r}")
        return self.facts

    def volumes(self) -> list[str]:
        return list(self.mounted)

    def rendering(self) -> bool:
        return self.busy


@dataclass
class PlanWorld:
    """A folder that counts as a Media Storage volume, a render root in it and a fresh backup."""

    volume: Path
    renders: Path
    backup: Path
    config: GuardConfig
    reader: StubReader
    free: int | Exception = GOOD_SPACE
    tools: set[str] = field(default_factory=lambda: {"ffprobe", "ffmpeg"})
    # The folders whose free space was asked for.
    asked: list[Path] = field(default_factory=list)

    def free_bytes(self, folder: Path) -> int:
        self.asked.append(folder)
        if isinstance(self.free, Exception):
            raise self.free
        return self.free

    def which(self, program: str) -> str | None:
        return f"/usr/bin/{program}" if program in self.tools else None

    def sources(self) -> PlanSources:
        return PlanSources(self.reader, self.config, self.free_bytes, self.which, lambda: NOW)

    def plan(self, timeline: str = "cut", **options: Any) -> RenderPlan:  # noqa: ANN401
        request = PlanRequest(timeline, **options)
        return Planner(self.sources()).plan(request)


def build_world(tmp_path: Path, backup_folder: Path, add_backup: Callable[..., Path]) -> PlanWorld:
    volume = tmp_path / "volume"
    renders = volume / "renders"
    renders.mkdir(parents=True)
    backup = add_backup("real_20261019.drp", age=60.0)
    config = GuardConfig(backup_dir=backup_folder, render_roots=(renders,), backup_max_age=1800.0)
    return PlanWorld(volume, renders, backup, config, StubReader([str(volume)]))


def codes(plan: RenderPlan, level: str | None = None) -> list[str]:
    return [f.code for f in plan.findings if level is None or f.level == level]
