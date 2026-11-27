"""A fake Resolve with a saved project, a cut and a render folder, for the render tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import ManualTime, Studio
from dvrkit import session as session_module
from dvrkit.deliver import MediaFacts
from dvrkit.guard_config import GuardConfig
from dvrkit.renders import prores_master
from resolve_fakes import FakeItem, FakeProject, FakeResolve, FakeTimeline, as_api

PROJECT = "real"
# 26 s at 30 fps, the length of the one master that was measured.
FRAMES = 780


def add_cut(project: FakeProject, name: str = "cut", frames: int = FRAMES) -> FakeTimeline:
    """A timeline with one video clip of `frames` frames; it becomes the open timeline."""
    timeline = project.pool.CreateEmptyTimeline(name)
    start = timeline.GetStartFrame()
    timeline.add(FakeItem(timeline, "video", 1, start, start + frames, (0, frames), "clip"))
    return timeline


def add_item(timeline: FakeTimeline, kind: str, track: int, first: int, last: int) -> FakeItem:
    """An item of a kind (`video`, `audio` or `transition`) from frame `first` to `last`."""
    start = timeline.GetStartFrame()
    item = FakeItem(timeline, kind, track, start + first, start + last, (0, last - first), "x")
    timeline.add(item)
    return item


def _timeline_settings(self: FakeTimeline) -> dict[str, Any]:
    own: dict[str, Any] | None = getattr(self, "own_settings", None)
    return dict(self.project.GetSettings() if own is None else own)


def give_timelines_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake timeline has no GetSettings: it answers its `own_settings`, else the project's."""
    monkeypatch.setattr(FakeTimeline, "GetSettings", _timeline_settings, raising=False)


def use_manual_time(monkeypatch: pytest.MonkeyPatch, manual_time: ManualTime) -> None:
    """Waits inside the session move a counter instead of the wall clock."""
    fake_time = SimpleNamespace(monotonic=manual_time.monotonic, sleep=manual_time.sleep)
    monkeypatch.setattr(session_module, "time", fake_time)


@dataclass
class Live:
    """A studio with `real` open, a cut in it, a render folder on a mounted volume, a backup."""

    studio: Studio
    volume: Path
    renders: Path
    cut: FakeTimeline
    backup: Path
    config: GuardConfig

    @property
    def project(self) -> FakeProject:
        return self.studio.project

    @property
    def fake(self) -> FakeResolve:
        return self.studio.resolve

    @property
    def api(self) -> Any:  # noqa: ANN401
        return as_api(self.studio.resolve)


def build_live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    **settings: str,
) -> Live:
    studio = make_studio(30.0, PROJECT, **settings)
    volume = tmp_path / "volume"
    renders = volume / "renders"
    renders.mkdir(parents=True)
    studio.resolve.storage.volumes = [str(volume)]
    cut = add_cut(studio.project)
    backup = add_backup("real_20261019.drp", age=60.0)
    config = GuardConfig(backup_dir=backup_folder, render_roots=(renders,), backup_max_age=1800.0)
    return Live(studio, volume, renders, cut, backup, config)


def queue_job(
    live: Live, name: str = "m", *, start: bool = False, folder: Path | None = None
) -> str:
    """Queues a master job of the open timeline the way the renderer does, and maybe starts it."""
    project = live.project
    assert project.SetCurrentRenderFormatAndCodec("mov", "ProRes422HQ")
    settings = {**prores_master(1080, 1920, 30).settings, "TargetDir": str(folder or live.renders)}
    assert project.SetRenderSettings({**settings, "CustomName": name})
    job = project.AddRenderJob()
    assert job
    assert not start or project.StartRendering([job], False)
    return job


def queue_jobs(live: Live, count: int) -> list[str]:
    return [queue_job(live, f"m{number}") for number in range(count)]


class ProbeStub:
    """Stands for ffprobe: answers one set of facts or one error, and notes what it was asked."""

    def __init__(self, answer: MediaFacts | Exception) -> None:
        self.answer = answer
        self.paths: list[Path] = []
        # Whether each file existed when it was asked about, as it must after a render.
        self.existed: list[bool] = []

    def __call__(self, path: Path) -> MediaFacts:
        self.paths.append(path)
        self.existed.append(path.exists())
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Spy:
    """Wraps a fake Resolve object and notes the name of every method called through it."""

    def __init__(self, target: object, calls: list[str]) -> None:
        self._target = target
        self._calls = calls

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        attribute = getattr(self._target, name)
        if not callable(attribute):
            return attribute

        def call(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            self._calls.append(name)
            return _spied(attribute(*args, **kwargs), self._calls)

        return call


def _spied(value: object, calls: list[str]) -> Any:  # noqa: ANN401
    if isinstance(value, list):
        return [_spied(item, calls) for item in value]
    if value is None or isinstance(value, str | int | float | dict):
        return value
    return Spy(value, calls)


def spied(resolve: object) -> tuple[Any, list[str]]:
    """The Resolve object as code sees it, and the list that fills with the calls it makes."""
    calls: list[str] = []
    return Spy(resolve, calls), calls


def only_getters(calls: list[str]) -> bool:
    """True when every call was a getter: it reads (`Get...`, `Is...`) and so changes nothing."""
    return all(name.startswith(("Get", "Is")) for name in calls)
