"""dvr-render --range: how IN-OUT is read, planned, queued in Resolve and judged on the file."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import ManualTime, Studio
from dvrkit.errors import ResolveError
from dvrkit.render_facts import FrameRange, estimate_size, parse_range
from dvrkit.render_plan import PlanRequest
from dvrkit.renders import Renderer, job_problems, prores_master
from render_cli_world import Cli, build_cli, finding_codes, report_of
from render_docs import good_master, timeline_facts
from render_live import (
    FRAMES,
    Live,
    build_live,
    give_timelines_settings,
    use_manual_time,
)
from render_run_world import GOOD_FACTS, build_run_world, make_plan, session_for
from resolve_fakes import as_api

START = 108000  # the first frame of a 30 fps timeline at 01:00:00:00
WINDOW = FrameRange(30, 90)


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
    # The master of a range is as long as the range, so that is what ffprobe is made to read.
    cli = build_cli(live)
    cli.probe.answer = good_master(timeline_facts(frames=WINDOW.frames))
    return cli


class TestParse:
    timeline = timeline_facts(start_frame=START)

    @pytest.mark.parametrize(
        ("text", "first", "end"),
        [
            ("30-90", 30, 90),
            ("0-780", 0, 780),
            ("01:00:01:00-01:00:03:00", 30, 90),
            ("01:00:00:00-60", 0, 60),
            ("30-01:00:03:00", 30, 90),
        ],
        ids=["frames", "whole", "timecodes", "mixed", "mixed other way"],
    )
    def test_frames_count_from_the_start_and_timecodes_are_those_resolve_shows(
        self, text: str, first: int, end: int
    ) -> None:
        assert parse_range(text, self.timeline) == FrameRange(first, end)

    @pytest.mark.parametrize(
        ("text", "says"),
        [
            ("90-30", "must end after it starts"),
            ("30-30", "must end after it starts"),
            ("30-781", "past the 780 frames"),
            ("00:59:59:00-01:00:01:00", "starts before the timeline does"),
            ("01:00:00:30-01:00:02:00", "is not a timecode at 30 fps"),
            ("30", "must look like"),
            ("a-b", "must look like"),
            ("1-2-3", "must look like"),
            ("-5-9", "must look like"),
        ],
    )
    def test_a_range_that_cannot_be_rendered_is_refused_with_its_value(
        self, text: str, says: str
    ) -> None:
        with pytest.raises(ValueError, match=says):
            parse_range(text, self.timeline)

    def test_a_request_refuses_a_malformed_range_before_resolve_is_asked(self) -> None:
        with pytest.raises(ValueError, match="the range must look like"):
            PlanRequest("cut", frame_range="soon")


class TestPlan:
    def test_the_range_sets_the_master_the_size_and_a_name_that_carries_it(
        self, live: Live
    ) -> None:
        plan = make_plan(live, name=None, frame_range="30-90")

        assert plan.frame_range == WINDOW
        assert plan.master.frames == 60
        assert plan.timeline.frames == FRAMES
        assert plan.name.endswith("_r30-90")
        assert plan.estimate == estimate_size(plan.master)
        assert plan.estimate.total_bytes < estimate_size(plan.timeline).total_bytes

    def test_a_name_given_by_the_user_carries_the_range_too(self, live: Live) -> None:
        plan = make_plan(live, name="proof", frame_range="30-90")

        assert plan.name == "proof_r30-90"
        assert plan.target.name == "proof_r30-90.mov"

    def test_a_name_given_with_no_range_is_kept_as_it_is(self, live: Live) -> None:
        assert make_plan(live, name="proof", frame_range=None).name == "proof"

    def test_a_name_too_long_for_the_range_to_join_it_is_refused(self, live: Live) -> None:
        with pytest.raises(ValueError, match="with the range"):
            make_plan(live, name="n" * 100, frame_range="30-90")

    def test_no_range_leaves_the_whole_timeline(self, live: Live) -> None:
        plan = make_plan(live)

        assert (plan.frame_range, plan.master) == (None, plan.timeline)

    def test_a_range_past_the_end_stops_the_plan(self, live: Live) -> None:
        with pytest.raises(ValueError, match="past the 780 frames"):
            make_plan(live, frame_range="30-900")

    def test_the_render_folder_and_overwrite_rules_still_apply(self, live: Live) -> None:
        (live.renders / "m_r30-90.mov").write_bytes(b"x")

        plan = make_plan(live, frame_range="30-90")

        assert "name_exists" in [finding.code for finding in plan.findings]


class TestRender:
    def render(self, live: Live, window: FrameRange | None, name: str = "m") -> Path:
        renderer = Renderer(session_for(live, ScriptedProbeNone()), live.renders, poll_s=0)
        return renderer.render(as_api(live.cut), name, prores_master(1080, 1920, 30), window)

    def test_the_marks_are_absolute_and_the_last_is_the_last_frame(self, live: Live) -> None:
        self.render(live, WINDOW)

        settings = live.project.render_settings
        assert (settings["SelectAllFrames"], settings["MarkIn"], settings["MarkOut"]) == (
            False,
            START + 30,
            START + 89,
        )
        (record,) = live.project.GetRenderJobList()
        assert (record["MarkIn"], record["MarkOut"]) == (START + 30, START + 89)

    def test_a_whole_render_after_a_range_covers_the_whole_timeline_again(self, live: Live) -> None:
        self.render(live, WINDOW, "first")
        self.render(live, None, "second")

        record = live.project.GetRenderJobList()[-1]
        assert live.project.render_settings["SelectAllFrames"] is True
        assert (record["MarkIn"], record["MarkOut"]) == (START, START + FRAMES - 1)

    def test_a_job_that_covers_other_frames_is_refused_and_not_started(
        self, live: Live, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        queue = live.project.AddRenderJob

        def widened() -> str:
            job = queue()
            live.project.render_jobs[job].record["MarkIn"] = START
            return job

        monkeypatch.setattr(live.project, "AddRenderJob", widened)

        with pytest.raises(ResolveError, match="not the range asked for"):
            self.render(live, WINDOW)

        assert live.project.IsRenderingInProgress() is False

    def test_a_whole_job_is_judged_against_the_whole_timeline_only(self, live: Live) -> None:
        record = {"MarkIn": START + 30, "MarkOut": START + 89}

        assert job_problems(record, {}, as_api(live.cut), WINDOW) == []
        assert job_problems(record, {}, as_api(live.cut)) == [
            f"it covers frames {START + 30} to {START + 89}, not the whole timeline"
        ]

    def test_a_window_that_is_no_range_is_refused(self, live: Live) -> None:
        with pytest.raises(ValueError, match="must be a FrameRange"):
            self.render(live, (30, 90))  # type: ignore[arg-type]


class ScriptedProbeNone:
    """A dialog probe that never sees a dialog."""

    def is_open(self) -> bool:
        return False


class TestRun:
    def test_a_master_as_long_as_the_range_passes_every_check(self, live: Live) -> None:
        world = build_run_world(live)
        world.probe.answer = good_master(timeline_facts(frames=WINDOW.frames))

        outcome = world.run(world.plan(frame_range="30-90"))

        assert (outcome.rendered, outcome.findings) == (True, ())

    def test_a_master_of_the_whole_timeline_fails_the_length_checks(self, live: Live) -> None:
        world = build_run_world(live)
        world.probe.answer = GOOD_FACTS

        outcome = world.run(world.plan(frame_range="30-90"))

        codes = [finding.code for finding in outcome.findings]
        assert {"master_length", "master_duration"} <= set(codes)


class TestCommand:
    def test_a_plan_shows_the_range_and_its_seconds(self, cli: Cli) -> None:
        result = cli("plan", "cut", "--dir", str(cli.live.renders), "--range", "30-90")

        assert result.code == 0
        assert "range: frames 30 to 90 (60 frames, 2.000 s)" in result.lines
        as_data = cli("plan", "cut", "--dir", str(cli.live.renders), "--range", "30-90", "--json")
        assert as_data.json["range"] == {"first": 30, "end": 90, "frames": 60}

    def test_a_run_renders_only_the_range_and_reports_it(self, cli: Cli) -> None:
        result = cli(
            "run",
            "cut",
            "--name",
            "part",
            "--dir",
            str(cli.live.renders),
            "--range",
            "30-90",
            "--json",
        )

        document = report_of(cli, "part_r30-90")
        assert result.code == 0, result.out + result.err
        assert finding_codes(document) == []
        assert document["range"] == {"first": 30, "end": 90, "frames": 60}
        (record,) = cli.live.project.GetRenderJobList()
        assert (record["MarkIn"], record["MarkOut"]) == (START + 30, START + 89)

    def test_a_range_beside_a_conform_plan_or_manifest_is_refused_before_anything_runs(
        self, cli: Cli, tmp_path: Path
    ) -> None:
        for option in ("--plan", "--manifest"):
            result = cli(
                "run",
                "cut",
                "--dir",
                str(cli.live.renders),
                "--range",
                "30-90",
                option,
                str(tmp_path / "x.json"),
            )

            assert result.code == 2
            assert "--range cannot go with --plan or --manifest" in result.err
        assert cli.live.project.GetRenderJobList() == []

    def test_a_bad_range_is_a_refusal_naming_the_value(self, cli: Cli) -> None:
        result = cli("plan", "cut", "--dir", str(cli.live.renders), "--range", "90-30")

        assert result.code == 2
        assert "must end after it starts, got 90 to 30" in result.err
