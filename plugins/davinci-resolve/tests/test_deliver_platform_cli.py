"""dvr-deliver --platform: the options, the text and the JSON it prints and the exit status."""

from __future__ import annotations

import io
import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from deliver_platform_docs import PLATFORM, row
from deliver_platform_world import MASTER_COLOUR_ROWS, PLATFORM_ROWS, World, build_world
from dvrkit import deliver_cli
from dvrkit.deliver import DeliveryError
from dvrkit.deliver_cli import execute, execute_platform, main
from dvrkit.deliver_cli_args import build_parser, parse_args
from dvrkit.deliver_cli_report import format_platform_report
from dvrkit.deliver_platform_model import PlatformReport, PlatformRequest
from dvrkit.deliver_platform_run import GateError
from dvrkit.platform_specs import PLATFORMS
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.verify_model import DecodeResult
from platform_docs import VERIFIED_ON
from test_deliver_cli import CLEAN_TEXT, MASTER_PATH, OUT_PATH, StubDeliverer
from verify_docs import measures

MASTER_ARGS = [str(MASTER_PATH), str(OUT_PATH)]


class StubPlatformDeliverer:
    """Hands back a prepared report or raises a prepared error, and notes what it was asked."""

    def __init__(self, outcome: PlatformReport | Exception) -> None:
        self.outcome = outcome
        self.requests: list[PlatformRequest] = []

    def deliver(self, request: PlatformRequest) -> PlatformReport:
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def world(tmp_path: Path) -> World:
    return build_world(tmp_path)


@pytest.fixture
def report(world: World) -> PlatformReport:
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def failing(world: World) -> PlatformReport:
    world.file = measures(decode=DecodeResult(1, ("moov atom not found",), 1))
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def troubled(world: World) -> PlatformReport:
    world.ffmpeg.delivered_changes = {"fps": 25.0}
    return world.deliverer().deliver(world.request(world.master()))


def run_platform(
    argv: list[str], outcome: PlatformReport | Exception
) -> tuple[int, str, str, StubPlatformDeliverer]:
    stub = StubPlatformDeliverer(outcome)
    out, err = io.StringIO(), io.StringIO()
    code = execute_platform(parse_args(argv), stub, out, err)
    return code, out.getvalue(), err.getvalue(), stub


class TestPlatformOption:
    def test_by_default_there_is_no_platform_and_nothing_that_goes_with_one(self) -> None:
        args = build_parser().parse_args(MASTER_ARGS)

        assert (args.platform, args.json, args.min_free_gib) == (None, False, None)

    @pytest.mark.parametrize("platform", PLATFORMS)
    def test_every_platform_of_the_specs_can_be_asked_for(self, platform: str) -> None:
        assert parse_args([*MASTER_ARGS, "--platform", platform]).platform == platform

    @pytest.mark.parametrize("platform", ["myspace", "master", ""])
    def test_a_name_that_is_no_platform_exits_two_and_lists_the_known_ones(
        self, capsys: pytest.CaptureFixture[str], platform: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args([*MASTER_ARGS, "--platform", platform])

        shown = capsys.readouterr()
        assert (stop.value.code, shown.out) == (2, "")
        assert f"invalid choice: {platform!r}" in shown.err
        assert all(known in shown.err for known in PLATFORMS)

    def test_the_options_that_go_with_a_platform_are_taken_with_their_types(self) -> None:
        args = parse_args([*MASTER_ARGS, "--platform", "x", "--json", "--min-free-gib", "0.5"])

        assert (args.json, args.min_free_gib) == (True, 0.5)

    @pytest.mark.parametrize(
        ("extra", "flag"),
        [(["--json"], "--json"), (["--min-free-gib", "1"], "--min-free-gib")],
    )
    def test_an_option_that_needs_a_platform_is_a_usage_mistake_without_one(
        self, capsys: pytest.CaptureFixture[str], extra: list[str], flag: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args([*MASTER_ARGS, "--profile", "simple", *extra])

        shown = capsys.readouterr()
        assert stop.value.code == 2
        assert shown.err.startswith("usage: dvr-deliver ")
        assert shown.err.splitlines()[-1].endswith(f"{flag} works only together with --platform")

    @pytest.fixture
    def help_text(self, capsys: pytest.CaptureFixture[str]) -> str:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--help"])
        return " ".join(capsys.readouterr().out.split())

    @pytest.mark.parametrize(
        "phrase",
        [
            "[--platform ID]",
            "[--min-free-gib MIN_FREE_GIB]",
            "[--json]",
            "With --platform the file is made to that platform's own preset",
            "a failed check is status 1 too, and the file is kept",
            f"deliver for one platform's preset: {', '.join(PLATFORMS)}",
            "(with --platform; default 2)",
            "print the report as one JSON object (with --platform)",
        ],
    )
    def test_the_help_shows_the_new_options_and_says_what_the_platform_changes(
        self, help_text: str, phrase: str
    ) -> None:
        assert phrase in help_text

    def test_a_bad_value_for_the_space_to_keep_free_is_a_usage_mistake(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            parse_args([*MASTER_ARGS, "--platform", "x", "--min-free-gib", "lots"])

        assert stop.value.code == 2
        assert "invalid float value: 'lots'" in capsys.readouterr().err


class TestWithoutAPlatform:
    def test_the_command_still_makes_the_deliverer_of_the_preset_and_prints_its_report(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub = StubDeliverer()
        monkeypatch.setattr(deliver_cli, "Deliverer", lambda spec: stub)
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)
        monkeypatch.setattr(deliver_cli, "PlatformDeliverer", self.never)

        code = main([*MASTER_ARGS, "--profile", "simple"])

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, CLEAN_TEXT + "\n", "")

    @staticmethod
    def never() -> None:
        raise AssertionError("the platform deliverer was made without --platform")

    def test_main_refuses_an_option_that_needs_a_platform_before_doing_anything(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(deliver_cli, "PlatformDeliverer", self.never)

        with pytest.raises(SystemExit) as stop:
            main([*MASTER_ARGS, "--profile", "simple", "--json"])

        assert stop.value.code == 2
        assert (
            capsys.readouterr()
            .err.splitlines()[-1]
            .endswith("--json works only together with --platform")
        )

    def test_the_default_execute_ignores_the_new_attributes(self) -> None:
        args = build_parser().parse_args(MASTER_ARGS)
        out, err = io.StringIO(), io.StringIO()

        assert execute(args, StubDeliverer(), out, err) == 0
        assert out.getvalue() == CLEAN_TEXT + "\n"


class TestExecutePlatform:
    def test_a_clean_delivery_prints_the_text_report_and_returns_zero(
        self, report: PlatformReport
    ) -> None:
        code, printed, err, _ = run_platform([*MASTER_ARGS, "--platform", PLATFORM], report)

        assert (code, err) == (0, "")
        assert printed == format_platform_report(report) + "\n"

    def test_the_request_has_the_default_cover_next_to_the_video_and_two_gib_kept_free(
        self, report: PlatformReport
    ) -> None:
        *_, stub = run_platform([*MASTER_ARGS, "--platform", "tiktok"], report)

        assert stub.requests == [
            PlatformRequest(MASTER_PATH, OUT_PATH, Path("/media/cut_cover.png"), "tiktok")
        ]

    def test_every_option_reaches_the_request(self, report: PlatformReport) -> None:
        argv = [*MASTER_ARGS, "--platform", "x", "--cover", "c.png", "--cover-at", "1.5"]
        *_, stub = run_platform([*argv, "--min-free-gib", "0.5"], report)

        assert stub.requests == [
            PlatformRequest(MASTER_PATH, OUT_PATH, Path("c.png"), "x", 1.5, 0.5)
        ]

    def test_a_failed_check_returns_one_and_still_prints_the_report(
        self, failing: PlatformReport
    ) -> None:
        code, printed, err, _ = run_platform([*MASTER_ARGS, "--platform", PLATFORM], failing)

        assert (code, err) == (1, "")
        assert printed.endswith("outcome   FAILED: failed check(s): decode; the files are kept\n")

    def test_a_problem_of_the_delivery_itself_returns_one(self, troubled: PlatformReport) -> None:
        code, printed, _, _ = run_platform([*MASTER_ARGS, "--platform", PLATFORM], troubled)

        assert code == 1
        assert "PROBLEM   frame rate is 25.00, not 30" in printed

    @pytest.mark.parametrize(("which", "code"), [("report", 0), ("failing", 1), ("troubled", 1)])
    def test_the_json_goes_to_stdout_alone_with_the_same_status(
        self, request: pytest.FixtureRequest, which: str, code: int
    ) -> None:
        outcome: PlatformReport = request.getfixturevalue(which)

        status, printed, err, _ = run_platform(
            [*MASTER_ARGS, "--platform", PLATFORM, "--json"], outcome
        )

        assert (status, err) == (code, "")
        assert printed == outcome.as_json()
        assert json.loads(printed)["ok"] is (code == 0)

    def test_a_gate_that_could_not_run_returns_one_with_the_reason_on_stderr_only(self) -> None:
        error = GateError("/media/cut.mp4 was written, but its gate could not run: no ffprobe")

        code, printed, err, _ = run_platform([*MASTER_ARGS, "--platform", "x"], error)

        assert (code, printed) == (1, "")
        assert err == f"dvr-deliver: {error}\n"

    @pytest.mark.parametrize(
        "error",
        [
            DeliveryError("refusing to overwrite existing file: /media/cut.mp4"),
            PlatformSpecsError("unknown platform 'x'; known: tiktok"),
            ValueError("cover time must be a number, 0 or more, got -1.0"),
            OSError("No space left on device"),
        ],
    )
    def test_a_refusal_returns_two_with_the_reason_on_stderr_only(self, error: Exception) -> None:
        code, printed, err, _ = run_platform([*MASTER_ARGS, "--platform", "x"], error)

        assert (code, printed) == (2, "")
        assert err == f"dvr-deliver: {error}\n"

    def test_a_cover_time_below_zero_is_refused_before_the_deliverer_is_asked(
        self, report: PlatformReport
    ) -> None:
        argv = [*MASTER_ARGS, "--platform", "x", "--cover-at", "-1"]

        code, printed, err, stub = run_platform(argv, report)

        assert (code, printed, stub.requests) == (2, "", [])
        assert err == "dvr-deliver: cover time must be a number, 0 or more, got -1.0\n"


class TestPlatformText:
    def test_the_report_is_the_plan_the_delivery_the_gate_and_the_outcome(
        self, world: World, report: PlatformReport
    ) -> None:
        folder = world.folder

        assert format_platform_report(report) == "\n".join(
            [
                f"plan      master 1080x1920 30.00 fps 10.00 s, {PLATFORM} takes 3 to 900 s",
                f"          video 10M + audio 192k: about 12.74 MB, {PLATFORM} takes up to 300 MB",
                f"          107.374 GB free in {folder}, 2 GiB kept free",
                f"recipe    keyframe_gap_s 2 from preset [{PLATFORM}.keyframe_gap_s[S3]]",
                f"recipe    closed_gop true from preset [{PLATFORM}.closed_gop[S3]]",
                "recipe    level - from default",
                "recipe    colour bt709/bt470m/bt709/tv from default",
                "recipe    video_profile high from default",
                "recipe    pix_fmt yuv420p from default",
                "recipe    video_bitrate 10M from default",
                "recipe    audio_bitrate 192k from default",
                "recipe    loudness_target_lufs -14 from default",
                "recipe    loudness_tolerance_lu 1 from default",
                "recipe    true_peak_max_dbtp -1 from default",
                f"recipe    duration_s 3 to 900 s from preset [{PLATFORM}.duration_s[S3]]",
                f"recipe    file_size_max 300000000 from preset [{PLATFORM}.file_size_max[S3]]",
                "colour    as the master's",
                "master    1080x1920 30.00 fps 10.00 s prores, -19.0 LUFS, true peak -3.0 dBTP",
                "finish    +5.00 dB gain, limiter at -2 dBFS",
                "delivered 1080x1920 30.00 fps 10.00 s h264 + aac 48000 Hz 2 ch, 0.0 Mbps, "
                "-14.0 LUFS, true peak -1.4 dBTP",
                f"cover     {world.cover}",
                "QC        ok",
                f"'{world.out}' against {PLATFORM}, preset verified {VERIFIED_ON}",
                f"skip container: not stated for {PLATFORM}",
                f"skip video: not stated for {PLATFORM}",
                "pass gop: largest keyframe gap 2 s; closed GOP (x264 wrote open_gop=0)",
                f"skip color: not stated for {PLATFORM}",
                f"skip audio: not stated for {PLATFORM}",
                "pass decode: decodes without a message",
                f"skip loudness: not stated for {PLATFORM}",
                "pass size: file size 2 MB; duration 3 s",
                "result: ok, 8 checks (3 pass, 0 warn, 0 FAIL, 5 skip)",
                "outcome   ok",
            ]
        )

    def test_a_value_decided_by_two_rows_names_both_with_a_comma_and_a_space(
        self, tmp_path: Path
    ) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS, row("duration_s", {"min": 5}, "s", "S9")])

        text = format_platform_report(world.deliverer().deliver(world.request(world.master())))

        assert (
            f"recipe    duration_s 5 to 900 s from preset "
            f"[{PLATFORM}.duration_s[S3], {PLATFORM}.duration_s[S9]]"
        ) in text.splitlines()

    def test_a_warning_of_the_gate_does_not_turn_its_result_line_into_a_failure(
        self, tmp_path: Path
    ) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS, row("loudness_target_lufs", -14, "LUFS")])

        text = format_platform_report(world.deliverer().deliver(world.request(world.master())))

        assert "result: ok, 8 checks (3 pass, 1 warn, 0 FAIL, 4 skip)" in text.splitlines()

    def test_rewritten_tags_are_listed_one_by_one_with_the_promise_that_only_labels_change(
        self, tmp_path: Path
    ) -> None:
        world = build_world(tmp_path, PLATFORM_ROWS, MASTER_COLOUR_ROWS)

        text = format_platform_report(world.deliverer().deliver(world.request(world.master())))

        assert (
            "colour    transfer bt470m -> bt709 (transfer bt470m is how Resolve tags a Rec.709 "
            "Gamma 2.2 output; only the tags change, no tone mapping or colour conversion is "
            "applied; not yet tested at the platform's ingest)"
        ) in text.splitlines()

    def test_a_platform_that_states_no_limits_has_a_plan_without_them(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, PLATFORM_ROWS[:2])

        lines = format_platform_report(
            world.deliverer().deliver(world.request(world.master()))
        ).splitlines()

        assert lines[0] == "plan      master 1080x1920 30.00 fps 10.00 s"
        assert lines[1] == "          video 10M + audio 192k: about 12.74 MB"

    def test_a_warning_of_the_plan_comes_after_the_colour_line(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS[:3], row("file_size_max", 5, "MB")])

        lines = format_platform_report(
            world.deliverer().deliver(world.request(world.master()))
        ).splitlines()

        colour = lines.index("colour    as the master's")
        assert lines[colour + 1].startswith("warn size_estimate_over_cap: at the target rates")

    def test_a_stale_preset_is_a_warning_line_of_the_gate_part(self, world: World) -> None:
        world.today = world.today + timedelta(days=200)

        lines = format_platform_report(
            world.deliverer().deliver(world.request(world.master()))
        ).splitlines()

        assert any(line.startswith("warn preset_stale: ") for line in lines)
        assert lines[-1] == "outcome   ok"

    @pytest.mark.parametrize(
        ("which", "line"),
        [
            ("failing", "outcome   FAILED: failed check(s): decode; the files are kept"),
            ("troubled", "outcome   FAILED: 1 QC problem(s); the files are kept"),
        ],
    )
    def test_the_outcome_line_names_what_failed(
        self, request: pytest.FixtureRequest, which: str, line: str
    ) -> None:
        outcome: PlatformReport = request.getfixturevalue(which)

        assert format_platform_report(outcome).splitlines()[-1] == line

    def test_a_delivery_that_failed_both_ways_names_both(self, world: World) -> None:
        world.file = measures(decode=DecodeResult(1, ("moov atom not found",), 1))
        world.ffmpeg.delivered_changes = {"fps": 25.0}

        text = format_platform_report(world.deliverer().deliver(world.request(world.master())))

        assert text.splitlines()[-1] == (
            "outcome   FAILED: 1 QC problem(s); failed check(s): decode; the files are kept"
        )


class TestMainWithAPlatform:
    @pytest.fixture
    def stub(
        self, report: PlatformReport, monkeypatch: pytest.MonkeyPatch
    ) -> StubPlatformDeliverer:
        stub = StubPlatformDeliverer(report)
        monkeypatch.setattr(deliver_cli, "PlatformDeliverer", lambda: stub)
        monkeypatch.setattr(deliver_cli, "Deliverer", self.never)
        return stub

    @staticmethod
    def never(spec: object) -> None:
        raise AssertionError("the plain deliverer was made with --platform")

    def test_it_delivers_through_the_platform_deliverer_and_returns_its_status(
        self,
        stub: StubPlatformDeliverer,
        report: PlatformReport,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)

        code = main([*MASTER_ARGS, "--platform", PLATFORM])

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, format_platform_report(report) + "\n", "")
        assert [request.platform for request in stub.requests] == [PLATFORM]

    def test_progress_is_logged_to_stderr_like_the_plain_command(
        self, stub: StubPlatformDeliverer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))

        main([*MASTER_ARGS, "--platform", PLATFORM])
        main([*MASTER_ARGS, "--platform", PLATFORM, "-v"])

        assert [call["level"] for call in calls] == [logging.INFO, logging.DEBUG]

    def test_a_character_the_terminal_cannot_show_is_escaped_not_fatal(
        self, stub: StubPlatformDeliverer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        escaped: list[object] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)
        monkeypatch.setattr(deliver_cli, "escape_unencodable", escaped.append)

        main([*MASTER_ARGS, "--platform", PLATFORM])

        assert len(escaped) == 1
