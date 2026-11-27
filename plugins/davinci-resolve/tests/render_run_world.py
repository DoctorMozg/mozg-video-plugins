"""What the render-run tests share: a plan read from the fake Resolve, a runner, and call notes."""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from conftest import NOW, ScriptedProbe
from dvrkit.deliver import MediaFacts
from dvrkit.dialogs import DialogProbe
from dvrkit.probe_rules import QcFinding
from dvrkit.render_plan import Planner, PlanRequest, PlanSources, RenderPlan
from dvrkit.render_reader import SessionReader
from dvrkit.render_run import MasterRun, PictureJudge, RunOutcome, SoundJudge
from dvrkit.session import ResolveSession
from dvrkit.sizes import GIB
from render_docs import good_master, timeline_facts
from render_live import PROJECT, Live, ProbeStub
from resolve_fakes import (
    FakeManager,
    FakeMediaStorage,
    FakePool,
    FakeProject,
    FakeResolve,
    FakeTimeline,
)
from resolve_fakes.render import FakeRenderApi

if TYPE_CHECKING:
    from DaVinciResolveScript import Timeline

GOOD_FACTS = good_master(timeline_facts())
FAKE_CLASSES = (
    FakeResolve,
    FakeManager,
    FakeProject,
    FakeRenderApi,
    FakeTimeline,
    FakePool,
    FakeMediaStorage,
)
# All a run may change: the open timeline, the render format and settings (which persist in the
# project) and one queued, started job.
WRITES = frozenset(
    {
        "SetCurrentTimeline",
        "SetCurrentRenderFormatAndCodec",
        "SetCurrentRenderMode",
        "SetRenderSettings",
        "AddRenderJob",
        "StartRendering",
    }
)
# Calls that delete work, switch the project or crash Resolve, none of which a render needs.
BANNED = frozenset(
    {
        "Quit",
        "CloseProject",
        "ArchiveProject",
        "RenderWithQuickExport",
        "LoadProject",
        "CreateProject",
        "DeleteProject",
        "DeleteRenderJob",
        "DeleteAllRenderJobs",
        "DeleteTimelines",
        "DeleteClips",
        "DeleteFolders",
    }
)


def dead(*args: object) -> None:
    """Stands for a method of a Resolve handle that died: it raises what a dead handle raises."""
    raise TypeError("'NoneType' object is not callable")


def fill(target: Path, data: bytes) -> None:
    """Sets what a file holds; unlike Path.write_bytes it answers nothing, as callbacks must."""
    target.write_bytes(data)


def finding_codes(outcome: RunOutcome, level: str | None = None) -> list[str]:
    return [f.code for f in outcome.findings if level is None or f.level == level]


def finding_messages(outcome: RunOutcome, code: str) -> list[str]:
    return [f.message for f in outcome.findings if f.code == code]


def make_plan(live: Live, timeline: str = "cut", **options: Any) -> RenderPlan:  # noqa: ANN401
    """The plan of a render of the cut into the render folder, read from the fake Resolve."""
    sources = PlanSources(
        SessionReader(live.api),
        live.config,
        lambda folder: 100 * GIB,
        lambda program: f"/usr/bin/{program}",
        lambda: NOW,
    )
    request = {"name": "m", "directory": live.renders, **options}
    return Planner(sources).plan(PlanRequest(timeline, **request))


def session_for(live: Live, dialogs: DialogProbe) -> ResolveSession:
    """A session bound to the project of the live fake, backing up into the temp folder."""
    return ResolveSession(live.api, PROJECT, dialogs=dialogs, backup_dir=live.config.backup_dir)


def tamper_job(live: Live, monkeypatch: pytest.MonkeyPatch, changes: dict[str, object]) -> None:
    """Makes the next AddRenderJob queue a job whose record differs from the settings."""
    queue = live.project.AddRenderJob

    def tampered() -> str:
        job = queue()
        live.project.render_jobs[job].record.update(changes)
        return job

    monkeypatch.setattr(live.project, "AddRenderJob", tampered)


def _noting(name: str, function: Callable[..., Any], calls: list[str]) -> Callable[..., Any]:
    @functools.wraps(function)
    def call(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        calls.append(name)
        return function(*args, **kwargs)

    return call


def record_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Notes the name of every public method the fakes run, in the order they run."""
    calls: list[str] = []
    for fake in FAKE_CLASSES:
        for name, member in list(vars(fake).items()):
            if not name.startswith("_") and callable(member):
                monkeypatch.setattr(fake, name, _noting(name, member, calls))
    return calls


def changes_among(calls: list[str]) -> set[str]:
    """The calls that were not getters: what a tool asked Resolve to change."""
    return {name for name in calls if not name.startswith(("Get", "Is"))}


@dataclass
class SoundCalls:
    """A sound check that notes each timeline it reads ahead of the render and each file it
    hears, and answers set findings or one error."""

    findings: list[QcFinding] = field(default_factory=list)
    error: Exception | None = None
    read: list[str] = field(default_factory=list)
    heard: list[tuple[Path, MediaFacts]] = field(default_factory=list)

    def before(self, timeline: Timeline) -> None:
        self.read.append(timeline.GetName())

    def __call__(self, path: Path, facts: MediaFacts) -> list[QcFinding]:
        self.heard.append((path, facts))
        if self.error is not None:
            raise self.error
        return list(self.findings)


@dataclass
class RunWorld:
    """A runner over the live fake with its probe, its dialog probe and the stuck notices."""

    live: Live
    probe: ProbeStub
    dialogs: DialogProbe
    runner: MasterRun
    stuck: list[str] = field(default_factory=list)

    def plan(self, **options: Any) -> RenderPlan:  # noqa: ANN401
        return make_plan(self.live, **options)

    def run(self, plan: RenderPlan | None = None, timeout_s: float = 30.0) -> RunOutcome:
        return self.runner.run(plan if plan is not None else self.plan(), timeout_s)


def build_run_world(
    live: Live,
    dialogs: DialogProbe | None = None,
    watch_s: float = 1.0,
    on_stuck: Callable[[], None] | None = None,
    sound: SoundJudge | None = None,
    cuts: PictureJudge | None = None,
) -> RunWorld:
    """`on_stuck` runs after the notice is noted, e.g. to free a call that waits on a dialog."""
    seen = dialogs if dialogs is not None else ScriptedProbe()
    stub = ProbeStub(GOOD_FACTS)
    stuck: list[str] = []

    def notice() -> None:
        stuck.append("stuck")
        if on_stuck is not None:
            on_stuck()

    runner = MasterRun(session_for(live, seen), stub, notice, watch_s, sound, cuts)
    return RunWorld(live, stub, seen, runner, stuck)


class DialogShowing:
    """A dialog probe that sees a dialog from the moment a call into Resolve began to wait."""

    def __init__(self, shown: threading.Event) -> None:
        self._shown = shown

    def is_open(self) -> bool:
        return self._shown.is_set()


def block_call(
    live: Live, dialog_up: threading.Event, released: threading.Event, method: str
) -> None:
    """The next `method` of the project raises a dialog and waits for its dismissal."""
    original = getattr(live.project, method)

    def blocked(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        dialog_up.set()
        released.wait(10)
        return original(*args, **kwargs)

    setattr(live.project, method, blocked)
