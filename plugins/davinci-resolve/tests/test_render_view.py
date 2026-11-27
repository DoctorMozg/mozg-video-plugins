"""The pages and the JSON of dvr-render: what a person reads and what a skill parses."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.backup_gate import Backup, BackupStatus
from dvrkit.probe_rules import QcFinding
from dvrkit.render_facts import BASIS
from dvrkit.render_plan import RenderPlan
from dvrkit.render_reader import JobList, JobView
from dvrkit.render_run import RunOutcome
from dvrkit.render_status import FileView, QueueView, StatusView
from dvrkit.render_view import (
    MASTER_TEXT,
    SOUND_TEXT,
    outcome_lines,
    outcome_payload,
    plan_lines,
    plan_payload,
    status_lines,
    status_payload,
)
from dvrkit.renders import prores_master
from dvrkit.sizes import GIB
from render_docs import good_master, timeline_facts
from render_world import PlanWorld, build_world

FACTS = good_master(timeline_facts())
CHANGES = [
    "make the timeline the open one",
    "set the render format and settings of the project, which persist there",
    "queue and start one render job",
    "leave Resolve on the Deliver page unless it was on Edit or Color, which it returns to",
]
JOB: dict[str, dict[str, object]] = {
    "record": {"JobId": "job-1", "OutputFilename": "m.mov", "TargetDir": "/v/renders"},
    "status": {"JobStatus": "Complete", "CompletionPercentage": 100},
}


@pytest.fixture
def world(tmp_path: Path, backup_folder: Path, add_backup: Callable[..., Path]) -> PlanWorld:
    world = build_world(tmp_path, backup_folder, add_backup)
    world.free = 50 * GIB
    return world


@pytest.fixture
def plan(world: PlanWorld) -> RenderPlan:
    return world.plan(name="m")


def outcome_of(plan: RenderPlan, **changes: Any) -> RunOutcome:  # noqa: ANN401
    done = RunOutcome(plan, True, JOB, 6, FACTS, plan.findings)
    return replace(done, **changes)


def job_view(**changes: Any) -> JobView:  # noqa: ANN401
    view = JobView("job-1", "Rendering", 40.0, "cut", "/v/renders", "m.mov", "")
    return replace(view, **changes)


def status_of(**changes: Any) -> StatusView:  # noqa: ANN401
    queue = QueueView("real", False, JobList(0, ()))
    return replace(StatusView(queue, None, ()), **changes)


def jsonable(payload: dict[str, object]) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(json.dumps(payload, allow_nan=False))
    return loaded


class TestPlanPage:
    def test_it_reads_as_a_page_a_person_can_check_before_saying_go(
        self, world: PlanWorld, plan: RenderPlan
    ) -> None:
        assert plan_lines(plan) == [
            "project: real",
            "timeline: cut: 1080x1920 at 30 fps, 780 frames (26.000 s), 3 video clip(s)",
            "master: ProRes 422 HQ in a QuickTime .mov, 24-bit PCM sound at 48 kHz",
            f"target: {world.renders}/m.mov",
            f"report: {world.renders}/m.mov.render.json",
            f"size: about 845.2 MiB ({BASIS})",
            "free space: 50.00 GiB (2.00 GiB must stay free)",
            "backup: real_20261019.drp, 60 s old (limit 30 min)",
            f"run would: {'; '.join(CHANGES)}",
            "plan: 0 fail, 0 warn",
        ]

    def test_the_master_it_names_is_the_one_the_spec_asks_for(self, plan: RenderPlan) -> None:
        spec = prores_master(1080, 1920, 30)

        sound = (spec.settings[key] for key in ("AudioCodec", "AudioBitDepth", "AudioSampleRate"))
        assert (spec.format, spec.codec, spec.extension) == ("mov", "ProRes422HQ", ".mov")
        assert tuple(sound) == ("lpcm", 24, 48000)
        assert (plan.spec.format, plan.spec.codec) == (spec.format, spec.codec)
        assert MASTER_TEXT == "ProRes 422 HQ in a QuickTime .mov, 24-bit PCM sound at 48 kHz"
        assert SOUND_TEXT == "24-bit PCM, 48 kHz"

    def test_every_finding_is_a_tagged_line_before_the_summary(self, world: PlanWorld) -> None:
        world.backup.unlink()
        world.reader.facts = timeline_facts(output_space="")

        lines = plan_lines(world.plan(name="m"))

        assert lines[-3].startswith("[FAIL] backup_missing: ")
        assert lines[-2].startswith("[warn] colour_not_judged: ")
        assert lines[-1] == "plan: 1 fail, 1 warn"
        assert "backup: none found" in lines

    def test_a_free_space_that_is_not_known_is_said_so(self, world: PlanWorld) -> None:
        world.free = OSError("gone")

        lines = plan_lines(world.plan(name="m"))

        assert "free space: not known (2.00 GiB must stay free)" in lines

    def test_names_with_control_characters_cannot_add_lines_or_escape_codes(
        self, world: PlanWorld
    ) -> None:
        hostile = "cut\x1b[31m\nFAKE: ok\x07"
        world.reader.project = "real\r\nplan: 0 fail"
        world.reader.facts = timeline_facts(name=hostile, output_space="\x1b]0;x\x07")

        lines = plan_lines(world.plan(hostile))

        assert len(lines) == 11
        assert not any(char in line for line in lines for char in "\x1b\x07\r\n")
        assert lines[0].startswith("project: real")

    def test_a_long_path_is_cut_rather_than_run_on(self, world: PlanWorld) -> None:
        deep = world.renders.joinpath(*["d" * 90] * 5)
        deep.mkdir(parents=True)

        lines = plan_lines(world.plan(name="m", directory=deep))

        assert all(len(line) <= 400 for line in lines)
        assert lines[3].endswith("…")


class TestPlanPayload:
    def test_the_whole_plan_is_json_with_the_names_the_report_uses(
        self, world: PlanWorld, plan: RenderPlan
    ) -> None:
        shown = jsonable(plan_payload(plan))

        assert set(shown) == {
            "project",
            "timeline",
            "range",
            "master",
            "folder",
            "name",
            "target",
            "report",
            "disk",
            "backup",
            "run_changes",
            "findings",
            "ok",
        }
        assert shown["master"] == {
            "format": "mov",
            "codec": "ProRes422HQ",
            "extension": ".mov",
            "sound": "24-bit PCM, 48 kHz",
        }
        assert shown["disk"] == {
            "video_bytes": 701_512_000,
            "sound_bytes": 7_488_000,
            "margin_percent": 25,
            "total_bytes": 886_250_000,
            "basis": BASIS,
            "free_bytes": 50 * GIB,
            "min_free_bytes": 2 * GIB,
        }
        assert shown["backup"] == {
            "fresh": True,
            "newest": str(world.backup),
            "age_seconds": 60.0,
            "max_age_seconds": 1800.0,
        }
        assert shown["target"] == str(world.renders / "m.mov")
        assert (shown["folder"], shown["name"]) == (str(world.renders), "m")
        assert shown["report"] == str(world.renders / "m.mov.render.json")
        assert shown["run_changes"] == CHANGES
        assert (shown["findings"], shown["ok"]) == ([], True)

    def test_a_stale_backup_is_said_so_and_its_age_is_rounded_to_a_thousandth(
        self, world: PlanWorld, plan: RenderPlan
    ) -> None:
        older = replace(plan, backup=BackupStatus(Backup(world.backup, 61.23456), False))

        shown = jsonable(plan_payload(older))["backup"]

        assert (shown["fresh"], shown["age_seconds"]) == (False, 61.235)  # type: ignore[index]

    def test_a_failing_plan_says_not_ok_and_lists_its_findings_as_objects(
        self, world: PlanWorld
    ) -> None:
        world.backup.unlink()
        world.free = OSError("gone")

        shown = jsonable(plan_payload(world.plan(name="m")))

        assert shown["ok"] is False
        assert shown["backup"]["newest"] is None  # type: ignore[index]
        assert shown["disk"]["free_bytes"] is None  # type: ignore[index]
        assert [(f["level"], f["code"]) for f in shown["findings"]] == [  # type: ignore[attr-defined]
            ("fail", "disk_unreadable"),
            ("fail", "backup_missing"),
        ]


class TestOutcomePage:
    def test_a_finished_run_reads_as_a_page_with_the_report_named(
        self, world: PlanWorld, plan: RenderPlan
    ) -> None:
        lines = outcome_lines(outcome_of(plan), report_written=True)

        assert lines[:5] == [
            "project: real",
            "timeline: cut: 1080x1920 at 30 fps, 780 frames (26.000 s), 3 video clip(s)",
            f"target: {world.renders}/m.mov",
            "rendered: yes",
            "job: job-1, status 'Complete', 100%",
        ]
        assert lines[5] == "file: 6 bytes (0.0 MiB)"
        assert lines[6].startswith("master: prores HQ yuv422p10le 1080x1920 at 30 fps, 780 frames")
        assert lines[-2:] == [
            f"report: {world.renders}/m.mov.render.json",
            "run: done (0 fail, 0 warn)",
        ]

    def test_a_failed_run_lists_what_went_wrong_and_names_no_report_that_is_not_there(
        self, plan: RenderPlan
    ) -> None:
        finding = QcFinding("fail", "render_failed", "the render did not finish cleanly: x")
        outcome = outcome_of(plan, rendered=False, job=None, size=None, facts=None)
        outcome = replace(outcome, findings=(finding,))

        lines = outcome_lines(outcome, report_written=False)

        assert lines[3:] == [
            "rendered: no",
            "job: none found in the render queue",
            "[FAIL] render_failed: the render did not finish cleanly: x",
            "run: failed (1 fail, 0 warn)",
        ]

    @pytest.mark.parametrize(
        ("status", "line"),
        [
            ({}, "job: job-1, no status"),
            ({"JobStatus": "Rendering"}, "job: job-1, status 'Rendering'"),
            (
                {"JobStatus": "Rendering", "CompletionPercentage": 42.5},
                "job: job-1, status 'Rendering', 42.5%",
            ),
            ({"JobStatus": "x", "CompletionPercentage": True}, "job: job-1, status 'x'"),
            (
                {"JobStatus": "Complete", "CompletionPercentage": 100.0},
                "job: job-1, status 'Complete', 100%",
            ),
        ],
    )
    def test_the_job_line_says_only_what_resolve_gave(
        self, plan: RenderPlan, status: dict[str, object], line: str
    ) -> None:
        job = {"record": JOB["record"], "status": status}

        assert outcome_lines(outcome_of(plan, job=job), False)[4] == line

    def test_words_from_resolve_cannot_break_the_page(self, plan: RenderPlan) -> None:
        job = {
            "record": {"JobId": "j\x1b[31m\nFAKE"},
            "status": {"JobStatus": "ok\nplan: 0 fail"},
        }

        lines = outcome_lines(outcome_of(plan, job=job), False)

        assert not any(char in line for line in lines for char in "\x1b\n")


class TestOutcomePayload:
    def test_the_report_holds_the_plan_the_job_the_facts_and_the_findings(
        self, plan: RenderPlan
    ) -> None:
        shown = jsonable(outcome_payload(outcome_of(plan)))

        assert shown["rendered"] is True
        assert shown["job"] == JOB
        assert shown["file"]["bytes"] == 6  # type: ignore[index]
        assert shown["file"]["facts"]["frames"] == 780  # type: ignore[index]
        assert shown["target"] == str(plan.target)
        assert shown["disk"]["total_bytes"] == 886_250_000  # type: ignore[index]
        assert (shown["findings"], shown["ok"]) == ([], True)

    def test_what_did_not_happen_is_null_and_a_failure_says_not_ok(self, plan: RenderPlan) -> None:
        finding = QcFinding("fail", "render_failed", "x")
        outcome = outcome_of(plan, rendered=False, job=None, size=None, facts=None)

        shown = jsonable(outcome_payload(replace(outcome, findings=(finding,))))

        assert (shown["job"], shown["file"], shown["rendered"]) == (None, None, False)
        assert shown["ok"] is False
        assert [f["code"] for f in shown["findings"]] == ["render_failed"]  # type: ignore[attr-defined]

    def test_a_file_that_ffprobe_could_not_read_has_a_size_and_no_facts(
        self, plan: RenderPlan
    ) -> None:
        shown = jsonable(outcome_payload(outcome_of(plan, facts=None)))

        assert shown["file"] == {"bytes": 6, "facts": None}


class TestStatusPage:
    def test_an_idle_resolve_shows_an_empty_queue(self) -> None:
        assert status_lines(status_of()) == [
            "project: real",
            "rendering: no",
            "queue: empty",
            "status: 0 fail, 0 warn",
        ]

    def test_a_running_job_shows_its_words_as_quoted_data(self) -> None:
        queue = QueueView("real", True, JobList(1, (job_view(),)))

        lines = status_lines(status_of(queue=queue))

        assert lines[1:4] == [
            "rendering: yes",
            "queue: 1 job(s)",
            "job job-1: status 'Rendering', 40%, timeline 'cut', output 'm.mov' in '/v/renders'",
        ]

    def test_a_job_that_failed_shows_its_error_and_one_without_a_percentage_says_so(self) -> None:
        failed = job_view(status="Failed", percent=None, error="disk full")
        queue = QueueView("real", False, JobList(1, (failed,)))

        job_line = status_lines(status_of(queue=queue))[3]

        assert job_line.endswith(
            "'Failed', no percentage, timeline 'cut', output 'm.mov' in '/v/renders', "
            "error 'disk full'"
        )

    def test_a_queue_longer_than_the_page_says_how_many_are_shown(self) -> None:
        queue = QueueView("real", False, JobList(25, (job_view(),) * 20))

        lines = status_lines(status_of(queue=queue))

        assert lines[2] == "queue: 25 job(s), the newest 20 shown"
        assert len(lines) == 2 + 1 + 20 + 1

    def test_without_a_project_only_the_findings_are_shown(self) -> None:
        finding = QcFinding("warn", "no_project", "no project is open in Resolve")

        lines = status_lines(StatusView(None, None, (finding,)))

        assert lines == [
            "[warn] no_project: no project is open in Resolve",
            "status: 0 fail, 1 warn",
        ]

    def test_a_file_shows_its_size_its_age_and_what_ffprobe_read(self, tmp_path: Path) -> None:
        file = FileView(tmp_path / "m.mov", 2048, 12.0, FACTS)

        lines = status_lines(status_of(file=file))

        assert lines[3] == f"file: {tmp_path}/m.mov"
        assert lines[4] == "size: 2048 bytes (0.0 MiB), written 12 s ago"
        assert lines[5].startswith("master: prores HQ ")

    def test_a_long_path_is_cut_on_the_status_page_too(self, tmp_path: Path) -> None:
        file = FileView(tmp_path.joinpath(*["d" * 90] * 5, "m.mov"), 1, 1.0, None)

        assert status_lines(status_of(file=file))[3].endswith("…")

    def test_a_file_without_facts_shows_no_master_line(self, tmp_path: Path) -> None:
        file = FileView(tmp_path / "m.mov", 0, 1.0, None)

        lines = status_lines(status_of(file=file))

        assert [line.split(":")[0] for line in lines[3:]] == ["file", "size", "status"]

    def test_words_from_resolve_cannot_break_the_page(self) -> None:
        hostile = job_view(
            job_id="j\x1b[31m", status="Done\nstatus: 0 fail", timeline="t\r\nx", error="e\x07"
        )
        queue = QueueView("real\nproject: other", False, JobList(1, (hostile,)))

        lines = status_lines(status_of(queue=queue))

        assert not any(char in line for line in lines for char in "\x1b\x07\r\n")
        assert lines[0].startswith("project: real")


class TestStatusPayload:
    def test_the_queue_and_the_file_are_there_in_plain_values(self, tmp_path: Path) -> None:
        queue = QueueView("real", True, JobList(1, (job_view(error="disk full"),)))
        file = FileView(tmp_path / "m.mov", 2048, 12.3456, FACTS)

        shown = jsonable(status_payload(StatusView(queue, file, ())))

        assert shown["project"] == "real"
        assert (shown["rendering"], shown["jobs_total"]) == (True, 1)
        assert shown["jobs"] == [
            {
                "id": "job-1",
                "status": "Rendering",
                "percent": 40.0,
                "timeline": "cut",
                "folder": "/v/renders",
                "output": "m.mov",
                "error": "disk full",
            }
        ]
        assert shown["file"]["bytes"] == 2048  # type: ignore[index]
        assert shown["file"]["age_seconds"] == 12.346  # type: ignore[index]
        assert shown["file"]["facts"]["frames"] == 780  # type: ignore[index]
        assert shown["ok"] is True

    def test_no_project_and_no_file_are_nulls_and_a_failure_is_not_ok(self) -> None:
        finding = QcFinding("fail", "dialog_open", "a dialog is open")

        shown = jsonable(status_payload(StatusView(None, None, (finding,))))

        assert (shown["project"], shown["rendering"], shown["jobs_total"]) == (None, None, None)
        assert (shown["jobs"], shown["file"], shown["ok"]) == ([], None, False)

    def test_the_words_of_resolve_are_kept_whole_in_json(self) -> None:
        hostile = job_view(status="Done\nx")
        queue = QueueView("real", False, JobList(1, (hostile,)))

        shown = jsonable(status_payload(status_of(queue=queue)))

        assert shown["jobs"][0]["status"] == "Done\nx"  # type: ignore[index]
