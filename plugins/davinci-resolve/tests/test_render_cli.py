"""The dvr-render command line over the fake Resolve: arguments in, pages, files and codes out."""

from __future__ import annotations

import io
import logging
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import NOW, ManualTime, ScriptedProbe, Studio
from dvrkit import render_run
from dvrkit.errors import ResolveError
from dvrkit.probe_rules import QcFinding
from dvrkit.render_cli import build_parser, execute
from dvrkit.render_review import ReviewError, ReviewOutcome, review_path
from dvrkit.sizes import GIB
from render_cli_world import Cli, build_cli, finding_codes, job_args, report_of
from render_docs import master
from render_live import (
    Live,
    add_cut,
    build_live,
    give_timelines_settings,
    queue_job,
    use_manual_time,
)
from render_run_world import (
    BANNED,
    WRITES,
    DialogShowing,
    block_call,
    changes_among,
    record_calls,
)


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
def cli(live: Live) -> Cli:
    return build_cli(live)


def spaced_folder(cli: Cli) -> Path:
    """A render folder whose path a shell must quote."""
    folder = cli.live.renders / "two words"
    folder.mkdir()
    return folder


class TestPlanCommand:
    def test_a_plan_prints_the_page_and_changes_nothing(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record_calls(monkeypatch)

        result = cli("plan", *job_args(cli))

        assert (result.code, result.err) == (0, "")
        assert result.lines[0] == "project: real"
        assert result.out.endswith("\nplan: 0 fail, 0 warn\n")
        assert changes_among(calls) == set()
        assert cli.live.project.render_jobs == {}

    def test_the_json_page_is_the_plan_as_data(self, cli: Cli) -> None:
        result = cli("plan", *job_args(cli), "--json")

        assert result.code == 0
        assert result.out.startswith('{\n  "project": "real",')
        assert result.out.endswith("}\n")
        assert result.json["ok"] is True
        assert result.json["target"] == str(cli.live.renders / "m.mov")

    def test_the_json_page_keeps_the_letters_of_a_name_as_they_are(self, cli: Cli) -> None:
        add_cut(cli.live.project, "caf\u00e9")

        result = cli("plan", *job_args(cli, "caf\u00e9"), "--json")

        assert result.code == 0
        assert result.json["timeline"]["name"] == "caf\u00e9"
        assert "caf\u00e9" in result.out

    def test_a_plan_that_would_not_run_exits_1_and_says_why(self, cli: Cli) -> None:
        cli.live.backup.unlink()

        result = cli("plan", *job_args(cli))

        assert result.code == 1
        failing = [line for line in result.lines if line.startswith("[FAIL] backup_missing")]
        assert "dvr-backup" in failing[0]
        assert result.lines[-1] == "plan: 1 fail, 0 warn"

    def test_the_name_the_folder_and_the_space_to_keep_free_reach_the_plan(self, cli: Cli) -> None:
        folder = cli.live.renders / "takes"
        folder.mkdir()

        result = cli(
            "plan",
            "cut",
            "--name",
            "take_2",
            "--dir",
            str(folder),
            "--min-free-gib",
            "7.5",
            "--json",
        )

        assert result.code == 0
        assert (result.json["folder"], result.json["name"]) == (str(folder), "take_2")
        assert result.json["disk"]["min_free_bytes"] == int(7.5 * GIB)

    def test_a_disk_too_small_for_the_master_and_the_space_to_keep_is_a_failure(
        self, cli: Cli
    ) -> None:
        result = cli("plan", *job_args(cli), "--min-free-gib", "100")

        assert result.code == 1
        assert any(line.startswith("[FAIL] disk_too_small") for line in result.lines)

    @pytest.mark.parametrize(
        ("options", "reason"),
        [
            (["--name", "a/b"], "the render name must be 1 to"),
            (["--min-free-gib", "-1"], "the space to keep free in GiB must be"),
            (["--dir", "relative/folder"], "the render folder must be an absolute path"),
        ],
    )
    def test_an_option_that_cannot_be_used_is_refused_before_resolve_is_asked(
        self,
        cli: Cli,
        options: list[str],
        reason: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls = record_calls(monkeypatch)

        result = cli("plan", "cut", *options)

        assert result.code == 2
        assert result.err.startswith(f"dvr-render: {reason}")
        assert (result.out, calls) == ("", [])

    def test_without_a_folder_and_without_render_roots_the_user_is_sent_to_dvr_init(
        self, cli: Cli
    ) -> None:
        cli.live.config = replace(cli.live.config, render_roots=())

        result = cli("plan", "cut")

        assert result.code == 2
        assert "no render folder: pass --dir, or run `dvr-init plan`" in result.err

    def test_a_timeline_that_is_not_in_the_project_is_named(self, cli: Cli) -> None:
        result = cli("plan", *job_args(cli, "no such cut"))

        assert result.code == 2
        assert result.err == "dvr-render: timeline 'no such cut' is not in project 'real'\n"

    def test_no_project_open_is_said_so(self, cli: Cli) -> None:
        cli.live.fake.manager.current = None

        result = cli("plan", *job_args(cli))

        assert result.code == 2
        assert "no project is open in Resolve: open the project to render first" in result.err

    def test_a_dialog_that_is_open_stops_the_plan_before_a_call_is_made(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli = build_cli(live, ScriptedProbe(default=True))
        calls = record_calls(monkeypatch)

        result = cli("plan", *job_args(cli))

        assert result.code == 2
        assert "a dialog is open in Resolve and would freeze every call" in result.err
        assert calls == []

    def test_a_dialog_check_that_cannot_look_does_not_stop_a_plan(
        self, live: Live, caplog: pytest.LogCaptureFixture
    ) -> None:
        cli = build_cli(live, ScriptedProbe(default=ResolveError("is DISPLAY set?")))

        with caplog.at_level(logging.WARNING):
            result = cli("plan", *job_args(cli))

        assert result.code == 0
        assert "going on without the dialog check: is DISPLAY set?" in caplog.text

    def test_a_resolve_that_does_not_connect_is_a_refusal_with_its_reason(self, cli: Cli) -> None:
        def refuse() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        result = cli.with_sources(connect=refuse)("plan", *job_args(cli))

        assert result.code == 2
        assert result.err == "dvr-render: Resolve did not answer: is it running?\n"

    def test_a_resolve_that_does_not_answer_ends_the_wait_with_a_reason(
        self, cli: Cli, request: pytest.FixtureRequest
    ) -> None:
        freed = threading.Event()
        request.addfinalizer(freed.set)

        def hang() -> Any:  # noqa: ANN401
            freed.wait(10)
            return cli.live.api

        result = cli.with_sources(connect=hang, read_limit_s=0.05)("plan", *job_args(cli))

        assert result.code == 2
        assert result.err == (
            "dvr-render: Resolve gave no answer within 0.05 s: a dialog may be blocking it; "
            "dismiss it and run again\n"
        )


class TestRunCommand:
    def test_a_run_renders_checks_the_file_and_writes_the_report(self, cli: Cli) -> None:
        result = cli("run", *job_args(cli))

        target = cli.live.renders / "m.mov"
        assert (result.code, target.read_bytes()) == (0, b"render")
        assert "rendered: yes" in result.lines
        assert f"report: {target}.render.json" in result.lines
        assert result.lines[-1] == "run: done (0 fail, 0 warn)"
        assert cli.probe.paths == [target]

    def test_it_says_on_stderr_what_it_is_about_to_do(self, cli: Cli) -> None:
        result = cli("run", *job_args(cli), "--timeout", "90")

        target = cli.live.renders / "m.mov"
        assert result.err == f"dvr-render: rendering timeline 'cut' to {target} (up to 90 s)\n"

    def test_the_report_holds_the_plan_the_job_and_the_facts_and_is_the_json_page(
        self, cli: Cli
    ) -> None:
        result = cli("run", *job_args(cli), "--json")

        report = report_of(cli)
        assert result.json == report
        assert (report["ok"], report["rendered"], report["findings"]) == (True, True, [])
        assert report["job"]["status"]["JobStatus"] == "Complete"
        assert report["file"]["bytes"] == 6
        assert report["file"]["facts"]["video_codec"] == "prores"

    def test_a_run_changes_only_what_a_render_needs_and_nothing_dangerous(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record_calls(monkeypatch)

        cli("run", *job_args(cli))

        # The run returns Resolve to the edit page it was on.
        assert changes_among(calls) == WRITES | {"OpenPage"}
        assert not BANNED & set(calls)
        assert cli.live.project.ui.page == "edit"

    def test_a_plan_that_would_not_run_is_shown_and_nothing_is_changed(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli.live.backup.unlink()
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli))

        assert result.code == 2
        assert any(line.startswith("[FAIL] backup_missing") for line in result.lines)
        assert result.err == (
            "dvr-render: not run: the plan has failing findings, so nothing was changed\n"
        )
        assert changes_among(calls) == set()
        assert list(cli.live.renders.iterdir()) == []

    def test_a_project_without_a_name_is_never_rendered(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(cli.live.project, "GetName", lambda: "Untitled Project")

        result = cli("run", *job_args(cli))

        assert result.code == 2
        assert any(line.startswith("[FAIL] untitled_project") for line in result.lines)
        assert cli.live.project.render_jobs == {}

    def test_a_dialog_that_is_open_stops_the_run_before_a_call_is_made(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli = build_cli(live, ScriptedProbe(default=True))
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli))

        assert result.code == 2
        assert "a dialog is open in Resolve and would freeze every call" in result.err
        assert calls == []

    def test_a_dialog_check_that_cannot_look_stops_a_run_where_a_plan_would_go_on(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cli = build_cli(live, ScriptedProbe(default=ResolveError("is DISPLAY set?")))
        calls = record_calls(monkeypatch)

        result = cli("run", *job_args(cli))

        assert result.code == 2
        assert result.err == (
            "dvr-render: cannot look for a dialog in Resolve (is DISPLAY set?): a render must "
            "not start blind, so nothing was rendered\n"
        )
        assert calls == []

    def test_a_master_that_fails_a_check_is_kept_and_the_run_fails(self, cli: Cli) -> None:
        cli.probe.answer = master(frames=779)

        result = cli("run", *job_args(cli))

        assert result.code == 1
        assert any(line.startswith("[FAIL] master_length") for line in result.lines)
        assert (cli.live.renders / "m.mov").exists()
        report = report_of(cli)
        assert (report["ok"], finding_codes(report)) == (False, ["master_length"])

    def test_a_master_without_sound_is_a_failed_check_not_a_crash(self, cli: Cli) -> None:
        target = cli.live.renders / "m.mov"
        cli.probe.answer = ResolveError(f"{target} has no audio stream")

        result = cli("run", *job_args(cli))

        assert result.code == 1
        assert finding_codes(report_of(cli)) == ["master_no_sound"]

    def test_a_render_that_fails_is_a_failed_run_with_a_report_and_no_file(self, cli: Cli) -> None:
        cli.live.project.render_error = "disk full"

        result = cli("run", *job_args(cli))

        assert result.code == 1
        assert not (cli.live.renders / "m.mov").exists()
        assert finding_codes(report_of(cli)) == ["render_failed"]
        assert report_of(cli)["rendered"] is False

    def test_a_render_that_outlasts_the_timeout_says_how_to_follow_it(self, cli: Cli) -> None:
        cli.live.project.render_polls = 10**6

        result = cli("run", *job_args(cli), "--timeout", "1")

        target = cli.live.renders / "m.mov"
        assert result.code == 1
        assert finding_codes(report_of(cli)) == [
            "render_failed",
            "page_not_restored",
            "still_rendering",
        ]
        assert "timed out after 1 s waiting for the render of timeline 'cut'" in result.out
        assert any(f"dvr-render status --file {target}" in line for line in result.lines)

    def test_a_report_that_appeared_during_the_render_is_never_overwritten(self, cli: Cli) -> None:
        report = cli.live.renders / "m.mov.render.json"

        def render(timeline: Any, settings: Any, target: Path) -> None:  # noqa: ANN401
            assert target.parent == cli.live.renders
            target.write_bytes(b"render")
            report.write_text("somebody else's", encoding="utf-8")

        cli.live.project.render_output = render

        result = cli("run", *job_args(cli))

        assert result.code == 1
        assert report.read_text(encoding="utf-8") == "somebody else's"
        assert (cli.live.renders / "m.mov").exists()
        assert any(line.startswith("[FAIL] report_unwritten: ") for line in result.lines)
        assert not any(line.startswith("report: ") for line in result.lines)

    def test_a_dialog_that_stays_open_ends_the_script_and_names_the_way_to_follow_the_render(
        self, live: Live, request: pytest.FixtureRequest
    ) -> None:
        dialog_up, released = threading.Event(), threading.Event()
        request.addfinalizer(released.set)
        cli = build_cli(live, DialogShowing(dialog_up), on_end=released.set)
        block_call(live, dialog_up, released, "AddRenderJob")
        folder = spaced_folder(cli)

        result = cli("run", *job_args(cli, folder=folder))

        target = f"'{folder}/m.mov'"
        assert cli.ended == ["ended"]
        assert (
            f"dvr-render: a dialog stays open in Resolve, so this script ends here. The render "
            f"to {target} may be running or blocked: dismiss the dialog, then run "
            f"`dvr-render status --file {target}`. No report was written.\n"
        ) in result.err

    def test_the_notice_leaves_the_buffer_before_the_script_ends(
        self, live: Live, request: pytest.FixtureRequest
    ) -> None:
        dialog_up, released = threading.Event(), threading.Event()
        request.addfinalizer(released.set)
        sent = io.BytesIO()
        seen: list[bytes] = []

        def on_end() -> None:
            seen.append(sent.getvalue())
            released.set()

        cli = build_cli(live, DialogShowing(dialog_up), on_end=on_end)
        block_call(live, dialog_up, released, "AddRenderJob")
        args = build_parser().parse_args(["run", *job_args(cli)])

        execute(args, cli.sources, io.StringIO(), io.TextIOWrapper(sent, encoding="utf-8"))

        assert b"No report was written." in seen[0]

    def test_an_interrupt_leaves_the_render_going_and_says_how_to_follow_it(
        self, cli: Cli, manual_time: ManualTime
    ) -> None:
        def interrupt() -> None:
            raise KeyboardInterrupt

        cli.live.project.render_polls = 10**6
        manual_time.at(1, interrupt)
        folder = spaced_folder(cli)

        result = cli("run", *job_args(cli, folder=folder))

        target = f"'{folder}/m.mov'"
        assert result.code == 130
        assert result.err.endswith(
            f"interrupted: Resolve may still be rendering {target}; run "
            f"`dvr-render status --file {target}` to follow it\n"
        )
        assert not (folder / "m.mov.render.json").exists()

    def test_only_a_keyboard_interrupt_is_turned_into_an_exit_status(
        self, cli: Cli, manual_time: ManualTime
    ) -> None:
        def leave() -> None:
            raise SystemExit(7)

        cli.live.project.render_polls = 10**6
        manual_time.at(1, leave)

        with pytest.raises(SystemExit) as stopped:
            cli("run", *job_args(cli))

        assert stopped.value.code == 7

    def test_the_watch_interval_of_the_sources_reaches_the_dialog_watch(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        watched: list[tuple[object, float]] = []

        @contextmanager
        def recording(probe: object, poll_s: float, on_stuck: Callable[[], None]) -> Iterator[None]:
            watched.append((probe, poll_s))
            yield

        monkeypatch.setattr(render_run, "dialog_watchdog", recording)

        cli.with_sources(watch_s=0.25)("run", *job_args(cli))

        assert watched == [(cli.dialogs, 0.25)]


class TestStatusCommand:
    def test_an_idle_resolve_shows_an_empty_queue(self, cli: Cli) -> None:
        result = cli("status")

        assert (result.code, result.err) == (0, "")
        assert result.lines == [
            "project: real",
            "rendering: no",
            "queue: empty",
            "status: 0 fail, 0 warn",
        ]

    def test_a_render_in_progress_is_shown_with_its_words_as_data(self, cli: Cli) -> None:
        cli.live.project.render_polls = 10**6
        queue_job(cli.live, "m", start=True)

        result = cli("status")

        assert result.code == 0
        assert result.lines[1:3] == ["rendering: yes", "queue: 1 job(s)"]
        assert "status 'Rendering'" in result.lines[3]
        assert "output 'm.mov'" in result.lines[3]

    def test_after_a_run_the_job_is_complete_and_the_file_is_read(self, cli: Cli) -> None:
        cli("run", *job_args(cli))
        target = cli.live.renders / "m.mov"
        os.utime(target, (NOW - 120, NOW - 120))

        result = cli("status", "--file", str(target))

        assert result.code == 0
        assert "status 'Complete', 100%" in result.lines[3]
        assert f"file: {target}" in result.lines
        assert "size: 6 bytes (0.0 MiB), written 2 min ago" in result.lines
        assert any(line.startswith("master: prores") for line in result.lines)

    def test_no_project_is_a_warning_and_not_a_failure(self, cli: Cli) -> None:
        cli.live.fake.manager.current = None

        result = cli("status")

        assert result.code == 0
        assert result.lines[0].startswith("[warn] no_project: ")

    def test_a_file_that_is_not_there_yet_is_a_warning_and_the_queue_is_still_shown(
        self, cli: Cli
    ) -> None:
        missing = cli.live.renders / "not_yet.mov"

        result = cli("status", "--file", str(missing))

        assert result.code == 0
        assert result.lines[0] == "project: real"
        assert any(line.startswith("[warn] file_missing: ") for line in result.lines)

    def test_a_resolve_that_is_down_fails_the_status_but_the_file_is_still_shown(
        self, cli: Cli
    ) -> None:
        target = cli.live.renders / "m.mov"
        target.write_bytes(b"x" * 2048)

        def refuse() -> Any:  # noqa: ANN401
            raise ResolveError("Resolve did not answer: is it running?")

        result = cli.with_sources(connect=refuse)("status", "--file", str(target))

        assert result.code == 2
        assert any(line.startswith("[FAIL] resolve_unreachable: ") for line in result.lines)
        assert f"file: {target}" in result.lines

    def test_a_resolve_that_does_not_answer_fails_the_status_within_the_read_limit(
        self, cli: Cli, request: pytest.FixtureRequest
    ) -> None:
        freed = threading.Event()
        request.addfinalizer(freed.set)

        def hang() -> Any:  # noqa: ANN401
            freed.wait(10)
            return cli.live.api

        result = cli.with_sources(connect=hang, read_limit_s=0.05)("status")

        assert result.code == 2
        assert any(line.startswith("[FAIL] resolve_silent: ") for line in result.lines)

    def test_the_json_page_is_the_status_as_data(self, cli: Cli) -> None:
        result = cli("status", "--json")

        assert result.code == 0
        assert (result.json["project"], result.json["rendering"]) == ("real", False)
        assert (result.json["jobs"], result.json["file"], result.json["ok"]) == ([], None, True)


def reviewed(*findings: QcFinding) -> Callable[[Path], ReviewOutcome]:
    """A review copy maker that records nothing on disk and reports these findings."""

    def review(master: Path) -> ReviewOutcome:
        return ReviewOutcome(master, review_path(master), -14.0, -14.2, True, findings)

    return review


def no_resolve() -> Any:  # noqa: ANN401
    raise AssertionError("a review copy must not connect to Resolve")


class TestReviewCommand:
    MASTER = Path("/renders/m.mov")

    def test_the_first_line_is_the_copy_and_nothing_asks_resolve(self, cli: Cli) -> None:
        result = cli.with_sources(review=reviewed(), connect=no_resolve)("review", str(self.MASTER))

        assert (result.code, result.err) == (0, "")
        assert result.lines == [
            "/renders/m_review.mp4",
            "loudness: -14.2 LUFS, master -14.0 LUFS",
            "review: done (0 fail, 0 warn)",
        ]

    def test_a_failed_check_exits_1_and_keeps_the_copy_named(self, cli: Cli) -> None:
        mute = QcFinding("fail", "gstreamer_no_audio", "GStreamer finds no sound in m_review.mp4")

        result = cli.with_sources(review=reviewed(mute))("review", str(self.MASTER), "--json")

        assert result.code == 1
        assert (result.json["review"], result.json["ok"]) == ("/renders/m_review.mp4", False)

    def test_a_copy_that_cannot_be_made_exits_2_with_the_reason(self, cli: Cli) -> None:
        def refuse(master: Path) -> ReviewOutcome:
            raise ReviewError("refusing to overwrite existing file: /renders/m_review.mp4")

        result = cli.with_sources(review=refuse)("review", str(self.MASTER))

        assert (result.code, result.out) == (2, "")
        assert "refusing to overwrite existing file: /renders/m_review.mp4" in result.err

    def test_the_master_is_required(self) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["review"])
