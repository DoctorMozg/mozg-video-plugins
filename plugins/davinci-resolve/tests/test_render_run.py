"""A master run: render the plan, read back the job; the refusals and the ways it ends."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import ManualTime, ScriptedProbe, Studio
from dvrkit import render_run
from dvrkit.errors import ResolveError
from dvrkit.render_run import MasterRun
from render_live import (
    Live,
    ProbeStub,
    add_cut,
    build_live,
    give_timelines_settings,
    queue_job,
    use_manual_time,
)
from render_run_world import (
    BANNED,
    GOOD_FACTS,
    WRITES,
    DialogShowing,
    RunWorld,
    block_call,
    build_run_world,
    changes_among,
    dead,
    fill,
    finding_codes,
    finding_messages,
    record_calls,
    session_for,
    tamper_job,
)
from resolve_fakes import FakeProject


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    manual_time: ManualTime,
) -> Live:
    give_timelines_settings(monkeypatch)
    use_manual_time(monkeypatch, manual_time)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


@pytest.fixture
def world(live: Live) -> RunWorld:
    return build_run_world(live)


class TestConstruction:
    def test_it_needs_a_session(self) -> None:
        with pytest.raises(ValueError, match="a run needs a ResolveSession, got 'session'"):
            MasterRun("session", ProbeStub(GOOD_FACTS), lambda: None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), None, "1", True])
    def test_the_dialog_watch_interval_must_be_a_positive_number(
        self, live: Live, seconds: object
    ) -> None:
        session = session_for(live, ScriptedProbe())

        with pytest.raises(ValueError, match="the dialog watch interval in seconds must be"):
            MasterRun(session, ProbeStub(GOOD_FACTS), lambda: None, seconds)  # type: ignore[arg-type]

    def test_the_default_watch_interval_is_one_second(self) -> None:
        assert render_run.WATCH_INTERVAL_S == 1.0


class TestRefusedBeforeResolveIsAsked:
    def test_a_plan_is_needed(self, world: RunWorld, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record_calls(monkeypatch)

        with pytest.raises(ValueError, match="a run needs a RenderPlan, got 'plan'"):
            world.runner.run("plan", 30.0)  # type: ignore[arg-type]

        assert calls == []

    def test_a_plan_with_a_failing_finding_is_never_run(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        world.live.backup.unlink()
        plan = world.plan()
        calls = record_calls(monkeypatch)

        with pytest.raises(ValueError, match="a plan with a failing finding is never run"):
            world.runner.run(plan, 30.0)

        assert plan.failed
        assert calls == []

    def test_a_plan_for_another_project_is_refused(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = replace(world.plan(), project="other")
        calls = record_calls(monkeypatch)

        with pytest.raises(
            ValueError, match="the plan is for project 'other', the session is bound to 'real'"
        ):
            world.runner.run(plan, 30.0)

        assert calls == []

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), None, "5", True])
    def test_a_timeout_that_is_no_positive_number_is_refused(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch, timeout: object
    ) -> None:
        plan = world.plan()
        calls = record_calls(monkeypatch)

        with pytest.raises(ValueError, match="the render timeout must be a positive number"):
            world.runner.run(plan, timeout)  # type: ignore[arg-type]

        assert calls == []

    def test_a_folder_that_vanished_since_the_plan_is_refused(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = world.plan()
        shutil.rmtree(world.live.renders)
        calls = record_calls(monkeypatch)

        with pytest.raises(ValueError, match="the render folder is not an existing folder"):
            world.runner.run(plan, 30.0)

        assert calls == []

    def test_a_dialog_check_that_cannot_look_stops_the_run_before_a_call(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        blind = ScriptedProbe([ResolveError("cannot look for dialogs: is DISPLAY set?")])
        world = build_run_world(live, blind)
        plan = world.plan()
        calls = record_calls(monkeypatch)

        with pytest.raises(ResolveError, match="cannot look for dialogs: is DISPLAY set"):
            world.runner.run(plan, 30.0)

        assert calls == []

    def test_a_timeline_that_vanished_since_the_plan_changes_nothing(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = world.plan()
        world.live.project.timelines.remove(world.live.cut)
        calls = record_calls(monkeypatch)

        with pytest.raises(ResolveError, match="timeline 'cut' is not in project 'real'"):
            world.runner.run(plan, 30.0)

        assert changes_among(calls) == set()
        assert world.live.project.render_jobs == {}

    def test_a_project_switched_since_the_plan_changes_nothing(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plan = world.plan()
        world.live.fake.manager.current = FakeProject("other")
        calls = record_calls(monkeypatch)

        with pytest.raises(ResolveError, match="the open project is 'other', not 'real'"):
            world.runner.run(plan, 30.0)

        assert changes_among(calls) == set()


class TestCleanRun:
    def test_a_correct_master_ends_without_a_finding(self, world: RunWorld) -> None:
        outcome = world.run()

        assert outcome.rendered is True
        assert outcome.findings == ()
        assert not outcome.failed

    def test_the_file_is_where_the_plan_said_and_it_is_what_resolve_wrote(
        self, world: RunWorld
    ) -> None:
        plan = world.plan()

        outcome = world.run(plan)

        assert outcome.plan is plan
        assert plan.target == world.live.renders / "m.mov"
        assert plan.target.read_bytes() == b"render"
        assert outcome.size == 6

    def test_ffprobe_is_asked_once_about_the_target_after_it_exists(self, world: RunWorld) -> None:
        outcome = world.run()

        assert world.probe.paths == [outcome.plan.target]
        assert world.probe.existed == [True]
        assert outcome.facts == GOOD_FACTS

    def test_the_job_of_this_run_is_recorded_with_its_final_status(self, world: RunWorld) -> None:
        outcome = world.run()

        assert outcome.job is not None
        record, status = outcome.job["record"], outcome.job["status"]
        assert record["OutputFilename"] == "m.mov"
        assert record["TargetDir"] == str(world.live.renders)
        assert record["TimelineName"] == "cut"
        assert status["JobStatus"] == "Complete"

    def test_a_run_changes_in_resolve_only_what_it_announces(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record_calls(monkeypatch)

        world.run()

        # OpenPage returns Resolve to the edit page it was on.
        assert changes_among(calls) == WRITES | {"OpenPage"}
        assert BANNED.isdisjoint(calls)

    def test_only_the_master_is_in_the_folder(self, world: RunWorld) -> None:
        world.run()

        assert [path.name for path in world.live.renders.iterdir()] == ["m.mov"]

    def test_a_quiet_run_gives_no_stuck_notice_and_leaves_no_watcher_behind(
        self, world: RunWorld
    ) -> None:
        world.run()

        assert world.stuck == []
        assert [t for t in threading.enumerate() if t.name == "dialog-watchdog"] == []

    def test_the_warnings_of_the_plan_stay_in_front_of_what_the_run_found(
        self, world: RunWorld
    ) -> None:
        world.live.project.settings["colorSpaceOutput"] = "Rec.2020"
        world.probe.answer = replace(GOOD_FACTS, width=720)

        outcome = world.run()

        assert finding_codes(outcome) == ["colour_not_judged", "master_size"]

    def test_a_slow_render_is_waited_for_before_the_file_is_judged(self, world: RunWorld) -> None:
        world.live.project.render_polls = 6

        outcome = world.run()

        assert outcome.rendered
        assert world.probe.existed == [True]

    def test_spaces_and_unicode_in_the_folder_and_the_timeline_name_are_no_trouble(
        self, world: RunWorld
    ) -> None:
        folder = world.live.renders / "мой мастер"
        folder.mkdir()
        add_cut(world.live.project, "Кадр 1 — final")
        plan = world.plan(timeline="Кадр 1 — final", directory=folder)

        outcome = world.run(plan)

        assert outcome.findings == ()
        assert outcome.plan.target.parent == folder
        assert outcome.size == 6


def answer_once(monkeypatch: pytest.MonkeyPatch, live: Live, method: str, first: object) -> None:
    """The first call of the fake's `method` raises `first` when it is an error, else answers it."""
    real = getattr(live.fake, method)
    calls: list[object] = []

    def once(*args: object) -> object:
        calls.append(args)
        if len(calls) > 1:
            return real(*args)
        if isinstance(first, Exception):
            raise first
        return first

    monkeypatch.setattr(live.fake, method, once)


class TestPage:
    @pytest.mark.parametrize("page", ["edit", "color"])
    def test_resolve_returns_to_the_edit_or_color_page_it_was_on_with_the_cut_open(
        self, world: RunWorld, page: str
    ) -> None:
        world.live.fake.OpenPage(page)

        outcome = world.run()

        assert (world.live.fake.GetCurrentPage(), outcome.findings) == (page, ())
        assert world.live.project.current is world.live.cut

    def test_the_page_is_read_before_the_render_and_opened_and_read_back_after_it(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record_calls(monkeypatch)

        world.run()

        opened = calls.index("OpenPage")
        assert calls.index("GetCurrentPage") < calls.index("GetCurrentRenderMode")
        assert opened > max(i for i, name in enumerate(calls) if name == "GetRenderJobStatus")
        assert calls[opened + 1] == "GetCurrentPage"

    def test_a_failed_render_returns_to_the_page_too(self, world: RunWorld) -> None:
        world.live.project.render_error = "disk full"

        outcome = world.run()

        assert finding_codes(outcome) == ["render_failed"]
        assert world.live.fake.GetCurrentPage() == "edit"

    def test_on_the_deliver_page_nothing_is_opened(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        world.live.fake.OpenPage("deliver")
        calls = record_calls(monkeypatch)

        outcome = world.run()

        assert ("OpenPage" in calls, outcome.findings) == (False, ())

    @pytest.mark.parametrize("page", ["media", "cut", "fusion", "fairlight"])
    def test_another_page_is_named_and_left_as_opening_it_was_never_measured(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch, page: str
    ) -> None:
        world.live.fake.ui.page = page
        calls = record_calls(monkeypatch)

        outcome = world.run()

        assert finding_messages(outcome, "page_not_restored") == [
            f"Resolve was on the '{page}' page before the render and is left on the 'deliver' "
            "page: only the edit and color pages are returned to"
        ]
        assert ("OpenPage" in calls, outcome.failed) == (False, False)

    @pytest.mark.parametrize(
        ("first", "why"),
        [
            (None, "it read None"),
            (ResolveError("the handle went stale"), "the handle went stale"),
        ],
    )
    def test_a_page_that_cannot_be_read_before_the_render_is_not_guessed(
        self,
        world: RunWorld,
        live: Live,
        monkeypatch: pytest.MonkeyPatch,
        first: object,
        why: str,
    ) -> None:
        answer_once(monkeypatch, live, "GetCurrentPage", first)

        outcome = world.run()

        assert finding_messages(outcome, "page_not_restored") == [
            f"the page before the render is unknown ({why}), so Resolve is left on the "
            "'deliver' page"
        ]
        assert live.fake.GetCurrentPage() == "deliver"

    @pytest.mark.parametrize(
        ("refusal", "says"),
        [
            (lambda name: False, "Resolve refused to open the edit page"),
            (lambda name: True, "Resolve shows the 'deliver' page, not 'edit'"),
            (dead, "unexpected TypeError: 'NoneType' object is not callable"),
        ],
    )
    def test_a_return_that_does_not_read_back_is_named_and_fails_nothing(
        self,
        world: RunWorld,
        live: Live,
        monkeypatch: pytest.MonkeyPatch,
        refusal: Callable[[str], object],
        says: str,
    ) -> None:
        monkeypatch.setattr(live.fake, "OpenPage", refusal)

        outcome = world.run()

        assert finding_messages(outcome, "page_not_restored") == [
            f"Resolve was not returned to the edit page it was on: {says}"
        ]
        assert (finding_codes(outcome), outcome.failed) == (["page_not_restored"], False)

    def test_a_page_after_the_render_that_cannot_be_read_is_said_so(
        self, world: RunWorld, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        live.fake.ui.page = "media"
        page = live.fake.GetCurrentPage
        asked: list[str] = []

        def second_dead() -> str:
            asked.append("page")
            if len(asked) > 1:
                raise ResolveError("gone")
            return page()

        monkeypatch.setattr(live.fake, "GetCurrentPage", second_dead)

        outcome = world.run()

        assert finding_messages(outcome, "page_not_restored")[0].endswith(
            "is left on a page it cannot name: only the edit and color pages are returned to"
        )


class TestRenderThatDoesNotFinish:
    def test_a_job_that_fails_in_resolve_names_resolves_reason(self, world: RunWorld) -> None:
        world.live.project.render_error = "disk full"

        outcome = world.run()

        assert not outcome.rendered
        assert finding_codes(outcome) == ["render_failed"]
        assert finding_messages(outcome, "render_failed") == [
            "the render did not finish cleanly: the render of timeline 'cut' ended as Failed: "
            "disk full"
        ]
        assert outcome.job is not None
        assert outcome.job["status"]["JobStatus"] == "Failed"
        assert (outcome.size, outcome.facts, world.probe.paths) == (None, None, [])

    def test_a_refused_job_is_named_and_leaves_no_record(self, world: RunWorld) -> None:
        world.live.project.refuse_add_job = True

        outcome = world.run()

        assert finding_messages(outcome, "render_failed") == [
            "the render did not finish cleanly: Resolve refused to queue a render job for "
            "timeline 'cut'"
        ]
        assert outcome.job is None
        assert finding_codes(outcome) == ["render_failed"]

    def test_a_queued_job_that_differs_from_the_request_is_not_started_and_is_shown(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tamper_job(world.live, monkeypatch, {"FormatWidth": 720})

        outcome = world.run()

        assert finding_codes(outcome) == ["render_failed"]
        assert "(FormatWidth is 720, not 1080); it was not started" in outcome.findings[0].message
        assert outcome.job is not None
        assert outcome.job["status"]["JobStatus"] == "Ready"
        assert outcome.size is None

    def test_another_render_that_began_after_the_plan_stops_the_run(self, world: RunWorld) -> None:
        plan = world.plan()
        queue_job(world.live, "other", start=True)

        outcome = world.run(plan)

        assert finding_messages(outcome, "render_failed") == [
            "the render did not finish cleanly: Resolve is rendering something else: wait "
            "for it to end"
        ]
        assert finding_codes(outcome) == ["render_failed"]
        assert outcome.job is None

    def test_a_render_past_the_timeout_says_how_to_follow_it(self, world: RunWorld) -> None:
        world.live.project.render_polls = 10**6

        outcome = world.run(timeout_s=1.0)

        assert not outcome.rendered
        assert finding_codes(outcome) == ["render_failed", "page_not_restored", "still_rendering"]
        assert finding_messages(outcome, "page_not_restored") == [
            "Resolve still renders, so it is left on the 'deliver' page and not returned to the "
            "edit page it was on"
        ]
        assert finding_messages(outcome, "render_failed") == [
            "the render did not finish cleanly: timed out after 1 s waiting for the render of "
            "timeline 'cut'"
        ]
        assert finding_messages(outcome, "still_rendering") == [
            "Resolve is still rendering, perhaps this job: wait for it to end, then run "
            f"dvr-render status --file {outcome.plan.target}"
        ]
        assert finding_codes(outcome, "fail") == ["render_failed", "still_rendering"]
        assert outcome.job is not None
        assert outcome.job["status"]["JobStatus"] == "Rendering"

    def test_a_failed_render_that_cannot_be_asked_about_is_not_called_still_rendering(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = world.live.project
        project.render_error = "disk full"
        plan = world.plan()
        status = project.GetRenderJobStatus

        def failing(job_id: str) -> dict[str, object]:
            reply: dict[str, object] = status(job_id)
            if reply["JobStatus"] == "Failed":
                monkeypatch.setattr(project, "IsRenderingInProgress", dead)
            return reply

        monkeypatch.setattr(project, "GetRenderJobStatus", failing)

        outcome = world.run(plan)

        assert finding_codes(outcome) == ["render_failed"]

    def test_the_command_to_follow_a_render_survives_a_path_with_spaces(
        self, world: RunWorld
    ) -> None:
        folder = world.live.renders / "my masters"
        folder.mkdir()
        world.live.project.render_polls = 10**6

        outcome = world.run(world.plan(directory=folder), timeout_s=1.0)

        assert finding_messages(outcome, "still_rendering")[0].endswith(f"--file '{folder}/m.mov'")

    def test_a_file_resolve_is_still_writing_is_sized_but_not_judged(
        self, world: RunWorld, manual_time: ManualTime
    ) -> None:
        world.live.project.render_polls = 10**6
        target = world.plan().target
        manual_time.at(1, lambda: fill(target, b"half"))

        outcome = world.run(timeout_s=1.0)

        assert finding_codes(outcome, "fail") == ["render_failed", "still_rendering"]
        assert (outcome.size, outcome.facts, world.probe.paths) == (4, None, [])

    def test_a_handle_that_dies_while_rendering_is_a_finding_not_a_crash(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(world.live.project, "SetRenderSettings", dead)

        outcome = world.run()

        assert finding_messages(outcome, "render_failed") == [
            "the render did not finish cleanly: Resolve stopped answering while rendering "
            "timeline 'cut' (TypeError: 'NoneType' object is not callable)"
        ]
        assert outcome.job is None

    def test_a_queue_that_cannot_be_read_at_all_adds_a_warning(
        self, world: RunWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(world.live.project, "GetRenderJobList", dead)

        outcome = world.run()

        assert [(f.level, f.code) for f in outcome.findings] == [
            ("fail", "render_failed"),
            ("warn", "job_record_unread"),
        ]
        assert outcome.failed

    def test_a_broken_render_leaves_the_folder_as_it_was(self, world: RunWorld) -> None:
        world.live.project.render_error = "disk full"

        world.run()

        assert list(world.live.renders.iterdir()) == []


class TestDialogDuringTheRender:
    def test_a_dialog_that_stays_open_while_a_call_waits_ends_the_script(
        self, live: Live, request: pytest.FixtureRequest
    ) -> None:
        dialog_up, released = threading.Event(), threading.Event()
        request.addfinalizer(released.set)
        blocked_when_told: list[bool] = []

        def on_stuck() -> None:
            blocked_when_told.append(not released.is_set())
            released.set()

        world = build_run_world(live, DialogShowing(dialog_up), watch_s=0.01, on_stuck=on_stuck)
        plan = world.plan()
        block_call(live, dialog_up, released, "IsRenderingInProgress")

        outcome = world.run(plan)

        assert world.stuck == ["stuck"]
        assert blocked_when_told == [True]
        assert outcome.rendered

    def test_the_watch_uses_the_sessions_dialog_probe_at_the_given_interval(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        watched: list[tuple[object, float]] = []

        @contextmanager
        def recording(probe: object, poll_s: float, on_stuck: Callable[[], None]) -> Iterator[None]:
            watched.append((probe, poll_s))
            yield

        monkeypatch.setattr(render_run, "dialog_watchdog", recording)
        world = build_run_world(live, watch_s=0.25)

        world.run()

        assert watched == [(world.dialogs, 0.25)]
