"""The status of the render queue and of a file: every source on its own, none hiding another."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import NOW, ScriptedProbe, Studio
from dvrkit.commands import CommandError
from dvrkit.errors import ResolveError
from dvrkit.render_reader import JobList
from dvrkit.render_status import (
    READ_LIMIT_S,
    FileView,
    QueueView,
    StatusReader,
    StatusSources,
    StatusView,
)
from render_docs import good_master, timeline_facts
from render_live import (
    Live,
    ProbeStub,
    build_live,
    give_timelines_settings,
    only_getters,
    queue_job,
    spied,
)

FACTS = good_master(timeline_facts())


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> Live:
    give_timelines_settings(monkeypatch)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


class Rig:
    """The status reader over a live fake, with the probe and the tool lookup in plain view."""

    def __init__(self, live: Live, **changes: Any) -> None:  # noqa: ANN401
        self.live = live
        self.probe = ProbeStub(FACTS)
        self.dialogs = ScriptedProbe()
        self.connects = 0
        self.tools = {"ffprobe"}
        options: dict[str, Any] = {
            "connect": self.connect,
            "dialogs": self.dialogs,
            "probe": self.probe,
            "which": lambda name: f"/usr/bin/{name}" if name in self.tools else None,
            "clock": lambda: NOW,
            "read_limit_s": 5.0,
        }
        self.sources = StatusSources(**{**options, **changes})
        self.reader = StatusReader(self.sources)

    def connect(self) -> Any:  # noqa: ANN401
        self.connects += 1
        return self.live.api

    def read(self, file: Path | None = None) -> StatusView:
        return self.reader.read(file)

    def write_master(self, name: str = "m.mov", *, age: float = 12.0, size: int = 2048) -> Path:
        path = self.live.renders / name
        path.write_bytes(b"x" * size)
        os.utime(path, (NOW - age, NOW - age))
        return path


@pytest.fixture
def rig(live: Live) -> Rig:
    return Rig(live)


def codes(view: StatusView, level: str | None = None) -> list[str]:
    return [f.code for f in view.findings if level is None or f.level == level]


def findings_of(view: StatusView) -> list[tuple[str, str, str]]:
    return [(f.level, f.code, f.message) for f in view.findings]


class TestSources:
    def test_the_default_limit_of_a_read_is_a_stated_number_of_seconds(self) -> None:
        assert READ_LIMIT_S == 30.0

    @pytest.mark.parametrize("limit", [0, -1, float("nan"), float("inf"), None, "5", True])
    def test_a_limit_that_is_no_positive_number_is_refused(self, rig: Rig, limit: object) -> None:
        with pytest.raises(ValueError, match="the limit of a read in seconds"):
            Rig(rig.live, read_limit_s=limit)

    def test_the_reader_needs_its_sources(self) -> None:
        with pytest.raises(ValueError, match="needs StatusSources"):
            StatusReader("sources")  # type: ignore[arg-type]

    @pytest.mark.parametrize("file", ["m.mov", 5, b"m.mov"])
    def test_a_file_has_to_be_a_path(self, rig: Rig, file: object) -> None:
        with pytest.raises(ValueError, match="the file to look at must be a Path"):
            rig.reader.read(file)  # type: ignore[arg-type]


class TestQueue:
    def test_an_idle_resolve_shows_an_empty_queue(self, rig: Rig) -> None:
        view = rig.read()

        assert view == StatusView(QueueView("real", False, JobList(0, ())), None, ())
        assert not view.failed

    def test_a_running_job_shows_as_rendering_with_its_target(self, rig: Rig) -> None:
        queue_job(rig.live, "m1", start=True)

        queue = rig.read().queue

        assert queue is not None
        assert queue.rendering is True
        (job,) = queue.jobs.jobs
        assert (job.status, job.timeline, job.output) == ("Rendering", "cut", "m1.mov")

    def test_a_queued_job_that_never_started_is_not_a_render(self, rig: Rig) -> None:
        queue_job(rig.live, "m1")

        queue = rig.read().queue

        assert queue is not None
        assert (queue.rendering, queue.jobs.total) == (False, 1)

    def test_the_project_that_is_open_now_is_the_one_named(self, rig: Rig) -> None:
        rig.live.fake.manager.current.name = "second project"  # type: ignore[union-attr]

        queue = rig.read().queue

        assert queue is not None
        assert queue.project == "second project"

    def test_no_project_is_a_warning_and_no_queue(self, rig: Rig) -> None:
        rig.live.fake.manager.current = None

        view = rig.read()

        assert view.queue is None
        assert findings_of(view) == [
            ("warn", "no_project", "no project is open in Resolve, so there is no queue to show")
        ]
        assert not view.failed

    def test_a_resolve_that_does_not_answer_the_connection_is_unreachable(self, rig: Rig) -> None:
        def refuse() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        view = Rig(rig.live, connect=refuse).read()

        assert view.queue is None
        assert [(f.level, f.code) for f in view.findings] == [("fail", "resolve_unreachable")]
        assert view.findings[0].message == (
            "cannot reach Resolve: Resolve did not answer: is it running?"
        )
        assert view.failed

    def test_a_connection_that_breaks_in_an_unforeseen_way_is_unreachable_too(
        self, rig: Rig
    ) -> None:
        def explode() -> Any:  # noqa: ANN401
            raise RuntimeError("boom")

        view = Rig(rig.live, connect=explode).read()

        assert codes(view) == ["resolve_unreachable"]
        assert "unexpected RuntimeError: boom" in view.findings[0].message

    def test_a_connection_that_never_returns_is_silence_not_an_error(
        self, rig: Rig, frozen_connect: Callable[[], Any]
    ) -> None:
        view = Rig(rig.live, connect=frozen_connect, read_limit_s=0.05).read()

        assert view.queue is None
        assert [(f.level, f.code) for f in view.findings] == [("fail", "resolve_silent")]
        assert view.findings[0].message == (
            "Resolve gave no answer within 0.05 s: a dialog may be blocking it; "
            "dismiss it and run again"
        )

    def test_a_read_that_never_returns_is_silence_too(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
    ) -> None:
        release = threading.Event()
        request.addfinalizer(release.set)
        monkeypatch.setattr(rig.live.project, "IsRenderingInProgress", lambda: release.wait(10))

        view = Rig(rig.live, read_limit_s=0.05).read()

        assert codes(view) == ["resolve_silent"]
        assert view.queue is None

    def test_a_read_that_fails_says_what_could_not_be_read(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def dead() -> None:
            raise TypeError("'NoneType' object is not callable")

        monkeypatch.setattr(rig.live.project, "GetRenderJobList", dead)

        view = rig.read()

        assert [(f.level, f.code) for f in view.findings] == [("fail", "queue_unread")]
        assert view.findings[0].message == (
            "cannot read the render queue: Resolve stopped answering while reading the render "
            "queue (TypeError: 'NoneType' object is not callable)"
        )
        assert view.queue is None

    def test_no_connection_is_made_without_a_reason(self, rig: Rig) -> None:
        rig.read()

        assert rig.connects == 1


class TestDialog:
    def test_a_dialog_that_is_open_stops_the_reading_before_a_call_is_made(self, rig: Rig) -> None:
        view = Rig(rig.live, dialogs=ScriptedProbe([True])).read()

        assert view.queue is None
        assert [(f.level, f.code) for f in view.findings] == [("fail", "dialog_open")]
        assert view.findings[0].message == (
            "a dialog is open in Resolve and would freeze every call: dismiss it, then run again"
        )

    def test_no_call_reaches_a_resolve_behind_a_dialog(self, rig: Rig) -> None:
        blocked = Rig(rig.live, dialogs=ScriptedProbe([True]))

        blocked.read()

        assert blocked.connects == 0

    def test_a_look_that_finds_nothing_lets_the_reading_go_on(self, rig: Rig) -> None:
        view = Rig(rig.live, dialogs=ScriptedProbe([False])).read()

        assert view.queue is not None
        assert view.findings == ()

    def test_a_look_that_cannot_be_made_is_logged_and_the_reading_goes_on(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        silent = ScriptedProbe([ResolveError("cannot look for dialogs: is DISPLAY set?")])

        with caplog.at_level(logging.WARNING):
            view = Rig(rig.live, dialogs=silent).read()

        assert view.queue is not None
        assert view.findings == ()
        assert "going on without the dialog check: cannot look for dialogs" in caplog.text

    def test_the_dialog_is_asked_about_once(self, rig: Rig) -> None:
        rig.read()

        assert rig.dialogs.looks == 1


class TestFile:
    def test_a_master_shows_its_size_its_age_and_what_ffprobe_reads(self, rig: Rig) -> None:
        path = rig.write_master(age=12.0, size=2048)

        view = rig.read(path)

        assert view.file == FileView(path, 2048, 12.0, FACTS)
        assert view.findings == ()
        assert rig.probe.paths == [path]

    def test_a_file_stamped_in_the_future_is_of_age_nothing(self, rig: Rig) -> None:
        path = rig.write_master(age=-30.0)

        file = rig.read(path).file

        assert file is not None
        assert file.age == 0.0

    def test_a_missing_file_is_a_warning_and_the_queue_is_still_shown(self, rig: Rig) -> None:
        missing = rig.live.renders / "not_yet.mov"

        view = rig.read(missing)

        assert view.file is None
        assert view.queue is not None
        assert [(f.level, f.code) for f in view.findings] == [("warn", "file_missing")]
        assert view.findings[0].message == (
            f"{str(missing)!r} does not exist; has the render written it yet?"
        )
        assert not view.failed

    def test_a_folder_is_no_file(self, rig: Rig) -> None:
        view = rig.read(rig.live.renders)

        assert view.file is None
        assert findings_of(view) == [
            ("warn", "file_not_a_file", f"{str(rig.live.renders)!r} is not a regular file")
        ]
        assert rig.probe.paths == []

    def test_a_file_without_bytes_is_said_so_and_not_probed(self, rig: Rig) -> None:
        path = rig.write_master(size=0)

        view = rig.read(path)

        assert view.file == FileView(path, 0, 12.0, None)
        assert findings_of(view) == [("warn", "file_empty", f"{str(path)!r} holds no bytes yet")]
        assert rig.probe.paths == []

    def test_without_ffprobe_the_size_is_all_there_is(self, rig: Rig) -> None:
        rig.tools.clear()
        path = rig.write_master(size=300)

        view = rig.read(path)

        assert view.file == FileView(path, 300, 12.0, None)
        assert findings_of(view) == [
            ("warn", "ffprobe_missing", "ffprobe is not installed, so only the size is shown")
        ]
        assert rig.probe.paths == []

    def test_a_file_ffprobe_cannot_read_yet_is_a_warning_with_the_reason(self, rig: Rig) -> None:
        rig.probe.answer = CommandError("ffprobe", "failed (moov atom not found)", ran=True)
        path = rig.write_master()

        view = rig.read(path)

        assert view.file == FileView(path, 2048, 12.0, None)
        assert [(f.level, f.code) for f in view.findings] == [("warn", "file_unreadable")]
        assert view.findings[0].message == (
            "ffprobe cannot read 'm.mov': 'ffprobe failed (moov atom not found)'; "
            "a file still being written has no index yet"
        )

    def test_a_long_reason_is_cut_so_that_the_hint_after_it_survives(self, rig: Rig) -> None:
        rig.probe.answer = CommandError("ffprobe", "failed (" + "x" * 300 + ")", ran=True)

        message = rig.read(rig.write_master()).findings[0].message

        assert message.endswith("; a file still being written has no index yet")
        assert "…" in message

    def test_a_probe_that_breaks_in_an_unforeseen_way_is_reported_not_raised(
        self, rig: Rig
    ) -> None:
        rig.probe.answer = RuntimeError("boom")

        view = rig.read(rig.write_master())

        assert codes(view) == ["file_unreadable"]
        assert "unexpected RuntimeError: boom" in view.findings[0].message

    def test_words_from_ffprobe_cannot_break_the_line(self, rig: Rig) -> None:
        rig.probe.answer = CommandError("ffprobe", "failed (x\x1b[31m\nFAKE: ok)", ran=True)

        message = rig.read(rig.write_master()).findings[0].message

        assert not any(char in message for char in "\x1b\n")

    def test_a_link_to_a_file_is_followed(self, rig: Rig) -> None:
        target = rig.write_master("real.mov", size=64)
        link = rig.live.renders / "link.mov"
        link.symlink_to(target)

        file = rig.read(link).file

        assert file is not None
        assert (file.path, file.size) == (link, 64)

    def test_a_link_that_leads_nowhere_is_a_missing_file(self, rig: Rig) -> None:
        link = rig.live.renders / "dangling.mov"
        link.symlink_to(rig.live.renders / "gone.mov")

        assert codes(rig.read(link)) == ["file_missing"]

    @pytest.mark.parametrize("name", ["my master.mov", "кадр 1.mov", "a'b.mov"])
    def test_spaces_and_unicode_in_a_name_are_no_trouble(self, rig: Rig, name: str) -> None:
        path = rig.write_master(name)

        view = rig.read(path)

        assert view.findings == ()
        assert rig.probe.paths == [path]

    def test_a_name_too_long_for_the_disk_is_a_warning_not_a_crash(self, rig: Rig) -> None:
        view = rig.read(rig.live.renders / ("x" * 300 + ".mov"))

        assert [(level, code) for level, code, _ in findings_of(view)] == [
            ("warn", "file_unreadable")
        ]
        assert view.file is None

    def test_a_name_with_a_null_character_is_a_warning_not_a_crash(self, rig: Rig) -> None:
        view = rig.read(Path("/tmp/a\x00b.mov"))

        assert [(level, code) for level, code, _ in findings_of(view)] == [
            ("warn", "file_unreadable")
        ]
        assert view.findings[0].message.startswith("cannot look at '/tmp/a\\x00b.mov': ")

    def test_a_file_that_is_not_asked_for_is_never_touched(self, rig: Rig) -> None:
        rig.write_master()

        view = rig.read()

        assert view.file is None
        assert rig.probe.paths == []

    def test_a_file_is_probed_once_per_reading(self, rig: Rig) -> None:
        path = rig.write_master()

        rig.read(path)
        rig.read(path)

        assert rig.probe.paths == [path, path]


class TestIndependence:
    def test_a_resolve_that_is_down_does_not_hide_the_file(self, rig: Rig) -> None:
        def refuse() -> Any:  # noqa: ANN401
            raise ResolveError("down")

        path = rig.write_master()

        view = Rig(rig.live, connect=refuse, probe=rig.probe).read(path)

        assert view.queue is None
        assert view.file is not None
        assert codes(view) == ["resolve_unreachable"]
        assert view.failed

    def test_a_dialog_does_not_hide_the_file(self, rig: Rig) -> None:
        path = rig.write_master()

        view = Rig(rig.live, dialogs=ScriptedProbe([True]), probe=rig.probe).read(path)

        assert view.file is not None
        assert codes(view) == ["dialog_open"]

    def test_a_file_that_cannot_be_read_does_not_hide_the_queue(self, rig: Rig) -> None:
        view = rig.read(rig.live.renders / "missing.mov")

        assert view.queue is not None
        assert view.file is None

    def test_the_findings_of_the_queue_come_before_those_of_the_file(self, rig: Rig) -> None:
        rig.live.fake.manager.current = None

        view = rig.read(rig.live.renders / "missing.mov")

        assert codes(view) == ["no_project", "file_missing"]

    def test_every_source_failing_at_once_is_every_finding(self, rig: Rig) -> None:
        view = Rig(rig.live, dialogs=ScriptedProbe([True])).read(Path("/no/such/file.mov"))

        assert codes(view) == ["dialog_open", "file_missing"]
        assert (view.queue, view.file) == (None, None)
        assert view.failed


class TestPurity:
    def test_the_whole_reading_calls_only_getters_and_changes_nothing(self, rig: Rig) -> None:
        queue_job(rig.live, "m1")
        path = rig.write_master()
        spy, calls = spied(rig.live.fake)
        page = rig.live.fake.GetCurrentPage()
        current = rig.live.project.current

        StatusReader(
            StatusSources(
                connect=lambda: spy,
                dialogs=rig.dialogs,
                probe=rig.probe,
                which=rig.sources.which,
                clock=rig.sources.clock,
            )
        ).read(path)

        assert calls
        assert only_getters(calls)
        assert rig.live.project.current is current
        assert rig.live.fake.GetCurrentPage() == page
