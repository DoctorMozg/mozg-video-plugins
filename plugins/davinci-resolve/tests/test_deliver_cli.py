"""dvr-deliver: the arguments it takes, the report it prints and the exit status it ends with."""

from __future__ import annotations

import io
import logging
import math
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit import deliver_cli, deliver_cli_args
from dvrkit.commands import CommandError
from dvrkit.deliver import (
    VERTICAL_1080X1920_30,
    DeliveryError,
    Finish,
    Loudness,
    MediaFacts,
    Report,
)
from dvrkit.deliver_cli import execute, main
from dvrkit.deliver_cli_args import build_parser
from dvrkit.deliver_cli_report import format_report

SOURCE_FOLDER = Path(deliver_cli.__file__).resolve().parents[1]
MASTER = MediaFacts(
    width=1080,
    height=1920,
    fps=30.0,
    duration=2.0,
    video_codec="prores",
    audio_codec="pcm_s16le",
    sample_rate=48000,
    channels=2,
)
DELIVERED = replace(MASTER, video_codec="h264", audio_codec="aac")
REPORT = Report(
    spec=VERTICAL_1080X1920_30,
    master=MASTER,
    master_loudness=Loudness(-19.0, -3.0),
    finish=Finish(5.0, "volume=5.00dB,alimiter=limit=0.7943", Loudness(-14.0, -1.4)),
    delivered=DELIVERED,
    delivered_loudness=Loudness(-14.1, -1.4),
    size_bytes=3_000_000,
    cover=Path("/media/cut_cover.png"),
    problems=[],
)
CLEAN_TEXT = (
    "master    1080x1920 30.00 fps 2.00 s prores, -19.0 LUFS, true peak -3.0 dBTP\n"
    "finish    +5.00 dB gain, limiter at -2 dBFS\n"
    "delivered 1080x1920 30.00 fps 2.00 s h264 + aac 48000 Hz 2 ch, 12.0 Mbps, "
    "-14.1 LUFS, true peak -1.4 dBTP\n"
    "cover     /media/cut_cover.png\n"
    "QC        ok"
)
MASTER_PATH, OUT_PATH = Path("/media/master.mov"), Path("/media/cut.mp4")


class StubDeliverer:
    """Hands back a prepared report or raises a prepared error, and notes what it was asked."""

    def __init__(self, outcome: Report | Exception = REPORT) -> None:
        self.outcome = outcome
        self.calls: list[tuple[Path, Path, Path, float | None]] = []

    def deliver(
        self, master: Path, out: Path, cover: Path, cover_at: float | None = None
    ) -> Report:
        self.calls.append((master, out, cover, cover_at))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def stub() -> StubDeliverer:
    return StubDeliverer()


def run(argv: list[str], deliverer: StubDeliverer) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(deliver_cli_args.parse_args([*argv, "--profile", "simple"]), deliverer, out, err)
    return code, out.getvalue(), err.getvalue()


class TestFormatReport:
    def test_a_clean_report_is_four_lines_and_a_verdict(self) -> None:
        assert format_report(REPORT) == CLEAN_TEXT

    def test_every_problem_gets_its_own_line_in_the_order_found(self) -> None:
        report = replace(REPORT, problems=["size is 720x1280, not 1080x1920", "true peak is 0.8"])

        lines = format_report(report).splitlines()

        assert lines[-2:] == [
            "PROBLEM   size is 720x1280, not 1080x1920",
            "PROBLEM   true peak is 0.8",
        ]
        assert "QC        ok" not in lines
        assert lines[:4] == CLEAN_TEXT.splitlines()[:4]

    def test_the_bitrate_is_the_size_over_the_length_of_the_delivered_file(self) -> None:
        longer = replace(DELIVERED, duration=4.0)

        text = format_report(replace(REPORT, delivered=longer, size_bytes=3_000_000))

        assert "4.00 s h264 + aac 48000 Hz 2 ch, 6.0 Mbps, " in text

    @pytest.mark.parametrize(
        ("size", "seconds", "shown"),
        [
            (125_000, 1.0, "1.0 Mbps"),
            (62_500, 0.5, "1.0 Mbps"),
            (3_000_000, 2.0, "12.0 Mbps"),
            (1_050_000, 8.0, "1.1 Mbps"),
            (1_049_999, 8.0, "1.0 Mbps"),
            (1, 0.001, "0.0 Mbps"),
        ],
    )
    def test_the_bitrate_is_in_megabits_of_a_million_rounded_to_a_tenth(
        self, size: int, seconds: float, shown: str
    ) -> None:
        delivered = replace(DELIVERED, duration=seconds)

        text = format_report(replace(REPORT, delivered=delivered, size_bytes=size))

        assert f" ch, {shown}, " in text

    @pytest.mark.parametrize("duration", [0.0, -1.0])
    def test_a_file_with_no_length_has_no_bitrate_and_still_gets_its_report(
        self, duration: float
    ) -> None:
        empty = replace(DELIVERED, duration=duration)

        text = format_report(replace(REPORT, delivered=empty, problems=["length is 0.00 s"]))

        assert "ch, unknown bitrate, -14.1 LUFS" in text
        assert text.endswith("PROBLEM   length is 0.00 s")

    @pytest.mark.parametrize(
        ("gain", "shown"),
        [(5.0, "+5.00"), (-3.2, "-3.20"), (0.0, "+0.00"), (12.0, "+12.00"), (7.126, "+7.13")],
    )
    def test_the_gain_is_shown_with_its_sign_and_two_decimals(
        self, gain: float, shown: str
    ) -> None:
        finish = replace(REPORT.finish, gain_db=gain)

        assert f"finish    {shown} dB gain, " in format_report(replace(REPORT, finish=finish))

    @pytest.mark.parametrize(("gain", "noted"), [(12.0, False), (12.01, True), (-20.0, False)])
    def test_a_gain_over_12_db_is_noted_as_lifting_the_noise_floor(
        self, gain: float, noted: bool
    ) -> None:
        finish = replace(REPORT.finish, gain_db=gain)

        finish_line = format_report(replace(REPORT, finish=finish)).splitlines()[1]

        assert ("lifts the noise floor" in finish_line) is noted

    @pytest.mark.parametrize(("ceiling", "shown"), [(-2.0, "-2"), (-1.5, "-1.5"), (0.0, "0")])
    def test_the_limiter_ceiling_comes_from_the_spec_of_the_report(
        self, ceiling: float, shown: str
    ) -> None:
        spec = replace(VERTICAL_1080X1920_30, limiter_ceiling_db=ceiling)

        assert f"limiter at {shown} dBFS" in format_report(replace(REPORT, spec=spec))

    def test_the_shape_and_codec_of_each_file_are_the_facts_of_that_file(self) -> None:
        other = replace(DELIVERED, width=720, height=1280, fps=25.0, duration=3.5, channels=1)

        lines = format_report(replace(REPORT, delivered=other)).splitlines()

        assert lines[0].startswith("master    1080x1920 30.00 fps 2.00 s prores, ")
        assert lines[2].startswith("delivered 720x1280 25.00 fps 3.50 s h264 + aac 48000 Hz 1 ch, ")

    def test_a_silent_file_shows_its_infinite_levels_as_they_are(self) -> None:
        silent = replace(REPORT, delivered_loudness=Loudness(-math.inf, -math.inf))

        assert "-inf LUFS, true peak -inf dBTP" in format_report(silent)

    def test_there_is_no_trailing_newline_for_the_caller_to_double(self) -> None:
        assert not format_report(REPORT).endswith("\n")


class TestExecute:
    def test_a_clean_delivery_prints_the_report_and_exits_zero(self, stub: StubDeliverer) -> None:
        code, out, err = run([str(MASTER_PATH), str(OUT_PATH)], stub)

        assert (code, out, err) == (0, CLEAN_TEXT + "\n", "")

    def test_problems_exit_one_but_the_report_still_goes_to_stdout(
        self, stub: StubDeliverer
    ) -> None:
        stub.outcome = replace(REPORT, problems=["true peak is -0.2 dBTP, limit -1"])

        code, out, err = run([str(MASTER_PATH), str(OUT_PATH)], stub)

        assert code == 1
        assert err == ""
        assert out.endswith("PROBLEM   true peak is -0.2 dBTP, limit -1\n")

    @pytest.mark.parametrize(
        "error",
        [
            DeliveryError("master not found: /media/master.mov"),
            CommandError("ffmpeg", "failed (Invalid data found)", ran=True),
            CommandError("ffprobe", "could not run (No such file or directory)", ran=False),
            ValueError("cover time must not be negative, got -1.0"),
            PermissionError("[Errno 13] Permission denied: '/media'"),
        ],
        ids=["delivery", "program failed", "program missing", "bad value", "no permission"],
    )
    def test_a_delivery_that_could_not_be_done_exits_two_and_says_why_on_stderr(
        self, stub: StubDeliverer, error: Exception
    ) -> None:
        stub.outcome = error

        code, out, err = run([str(MASTER_PATH), str(OUT_PATH)], stub)

        assert (code, out) == (2, "")
        assert err == f"dvr-deliver: {error}\n"

    def test_a_bug_is_not_dressed_up_as_a_refusal(self, stub: StubDeliverer) -> None:
        stub.outcome = RuntimeError("an unforeseen state")

        with pytest.raises(RuntimeError, match="unforeseen"):
            run([str(MASTER_PATH), str(OUT_PATH)], stub)

    def test_the_arguments_reach_the_deliverer_in_order(self, stub: StubDeliverer) -> None:
        run([str(MASTER_PATH), str(OUT_PATH), "--cover", "/x/c.png", "--cover-at", "0.5"], stub)

        assert stub.calls == [(MASTER_PATH, OUT_PATH, Path("/x/c.png"), 0.5)]

    def test_without_a_cover_time_the_deliverer_is_left_to_use_its_spec(
        self, stub: StubDeliverer
    ) -> None:
        run([str(MASTER_PATH), str(OUT_PATH)], stub)

        ((_, _, _, cover_at),) = stub.calls
        assert cover_at is None

    def test_the_first_frame_can_be_asked_for_by_name(self, stub: StubDeliverer) -> None:
        run([str(MASTER_PATH), str(OUT_PATH), "--cover-at", "0"], stub)

        ((_, _, _, cover_at),) = stub.calls
        assert cover_at == 0.0

    def test_the_report_is_never_printed_for_a_delivery_that_failed(
        self, stub: StubDeliverer
    ) -> None:
        stub.outcome = DeliveryError("refusing to overwrite existing file: /media/cut.mp4")

        _, out, _ = run([str(MASTER_PATH), str(OUT_PATH)], stub)

        assert "QC" not in out


class TestDefaultCover:
    @pytest.mark.parametrize(
        ("out", "cover"),
        [
            ("/media/cut.mp4", "/media/cut_cover.png"),
            ("/media/my.final.mp4", "/media/my.final_cover.png"),
            ("/media/clip", "/media/clip_cover.png"),
            ("relative/cut.mp4", "relative/cut_cover.png"),
            ("cut.mp4", "cut_cover.png"),
            ("/media/a b (1).mp4", "/media/a b (1)_cover.png"),
            ("/media/.hidden", "/media/.hidden_cover.png"),
        ],
    )
    def test_it_sits_next_to_the_video_under_its_name(
        self, stub: StubDeliverer, out: str, cover: str
    ) -> None:
        run([str(MASTER_PATH), out], stub)

        ((_, _, chosen, _),) = stub.calls
        assert chosen == Path(cover)

    def test_a_cover_named_on_the_command_line_is_taken_as_it_is(self, stub: StubDeliverer) -> None:
        run([str(MASTER_PATH), str(OUT_PATH), "--cover", "elsewhere/poster.png"], stub)

        ((_, _, chosen, _),) = stub.calls
        assert chosen == Path("elsewhere/poster.png")

    @pytest.mark.parametrize("out", [".", "/"])
    def test_an_output_with_no_name_to_derive_one_from_is_refused_not_crashed(
        self, stub: StubDeliverer, out: str
    ) -> None:
        code, printed, err = run([str(MASTER_PATH), out], stub)

        assert (code, printed) == (2, "")
        assert err.startswith("dvr-deliver: ")
        assert "empty name" in err
        assert stub.calls == []


class TestParser:
    def test_the_defaults_leave_everything_optional_to_the_spec(self) -> None:
        args = build_parser().parse_args(["in.mov", "out.mp4"])

        assert args.master == Path("in.mov")
        assert args.out == Path("out.mp4")
        assert (args.cover, args.cover_at, args.verbose) == (None, None, False)
        assert (args.film, args.profile) == (None, None)

    def test_a_platform_brings_its_own_preset_so_a_profile_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            deliver_cli_args.parse_args(
                ["in.mov", "out.mp4", "--platform", "tiktok", "--profile", "review"]
            )

        assert stop.value.code == 2
        assert "--platform has its own preset: leave --profile out" in capsys.readouterr().err

    def test_every_option_is_taken_with_its_type(self) -> None:
        args = deliver_cli_args.parse_args(
            [
                "in.mov",
                "out.mp4",
                "--profile",
                "simple",
                "--cover",
                "c.png",
                "--cover-at",
                "1.25",
                "-v",
            ]
        )

        assert args.cover == Path("c.png")
        assert args.cover_at == 1.25
        assert args.verbose is True

    def test_the_long_spelling_of_verbose_is_taken_too(self) -> None:
        assert build_parser().parse_args(["in.mov", "out.mp4", "--verbose"]).verbose is True

    def test_options_may_come_before_the_files(self) -> None:
        args = build_parser().parse_args(["--cover-at", "2", "in.mov", "out.mp4"])

        assert (args.master, args.out, args.cover_at) == (Path("in.mov"), Path("out.mp4"), 2.0)

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            ([], "the following arguments are required: master"),
            (["a.mov", "b.mp4", "c.png"], "unrecognized arguments: c.png"),
            (["a.mov", "b.mp4", "--cover-at", "soon"], "invalid float value: 'soon'"),
            (["a.mov", "b.mp4", "--cover-at"], "expected one argument"),
            (["a.mov", "b.mp4", "--cover"], "expected one argument"),
            (["a.mov", "b.mp4", "--target", "x"], "unrecognized arguments: --target x"),
        ],
    )
    def test_a_usage_mistake_exits_two_with_the_usage_line(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        shown = capsys.readouterr()
        assert stop.value.code == 2
        assert shown.out == ""
        assert shown.err.startswith("usage: dvr-deliver ")
        assert complaint in shown.err

    def test_the_help_says_what_each_exit_status_means(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert stop.value.code == 0
        assert "Exit status: 0 clean, 1 the QC found problems" in text
        assert "2 nothing was delivered" in text

    def test_the_help_names_the_size_and_rate_it_delivers_and_refuses_others(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert "Encodes a 1080x1920 30 fps ProRes master" in text
        assert (
            "A master of another size or rate is refused, unless --profile review delivers it "
            "at its own size, rate and colour tags." in text
        )

    def test_the_help_names_the_default_cover_time_of_the_preset(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--help"])

        assert "(default 1)" in " ".join(capsys.readouterr().out.split())

    def test_the_help_follows_the_preset_and_does_not_repeat_its_numbers(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        other = replace(VERTICAL_1080X1920_30, width=720, height=1280, fps=25.0, cover_at=2.5)
        monkeypatch.setattr(deliver_cli_args, "PRESET", other)

        with pytest.raises(SystemExit):
            build_parser().parse_args(["--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert "Encodes a 720x1280 25 fps ProRes master" in text
        assert "(default 2.5)" in text

    def test_the_usage_line_shows_every_option_by_its_spelling(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--help"])

        text = " ".join(capsys.readouterr().out.split())
        for spelling in [
            "[-h]",
            "[--film DIR]",
            "[--cover FILE]",
            "[--cover-at COVER_AT]",
            "[-v]",
        ]:
            assert spelling in text


class TestMain:
    @pytest.fixture
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    @pytest.fixture
    def made_with(self, monkeypatch: pytest.MonkeyPatch, stub: StubDeliverer) -> list[object]:
        """The specs the command built a deliverer for; the deliverer itself is the stub."""
        specs: list[object] = []

        def build(spec: object) -> StubDeliverer:
            specs.append(spec)
            return stub

        monkeypatch.setattr(deliver_cli, "Deliverer", build)
        return specs

    def test_it_delivers_with_the_vertical_preset_and_returns_the_exit_status(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        stub: StubDeliverer,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main([str(MASTER_PATH), str(OUT_PATH), "--profile", "simple"])

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, CLEAN_TEXT + "\n", "")
        assert made_with == [VERTICAL_1080X1920_30]
        assert [call[:2] for call in stub.calls] == [(MASTER_PATH, OUT_PATH)]

    def test_problems_make_it_return_one(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        stub: StubDeliverer,
    ) -> None:
        stub.outcome = replace(REPORT, problems=["length is 9.00 s, the master is 2.00 s"])

        assert main([str(MASTER_PATH), str(OUT_PATH), "--profile", "simple"]) == 1

    def test_a_refusal_goes_to_stderr_and_makes_it_return_two(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        stub: StubDeliverer,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        stub.outcome = DeliveryError("master not found: /media/master.mov")

        code = main([str(MASTER_PATH), str(OUT_PATH), "--profile", "simple"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == "dvr-deliver: master not found: /media/master.mov\n"

    def test_the_review_profile_takes_its_spec_from_the_master(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        stub: StubDeliverer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(deliver_cli, "ReviewDeliverer", lambda: stub)

        assert main([str(MASTER_PATH), str(OUT_PATH), "--profile", "review"]) == 0
        assert made_with == []
        assert [call[:2] for call in stub.calls] == [(MASTER_PATH, OUT_PATH)]

    def test_the_arguments_default_to_the_command_line(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        stub: StubDeliverer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        arguments = ["a.mov", "b.mp4", "--profile", "simple", "--cover-at", "0.25"]
        monkeypatch.setattr("sys.argv", ["dvr-deliver", *arguments])

        assert main() == 0
        assert stub.calls == [(Path("a.mov"), Path("b.mp4"), Path("b_cover.png"), 0.25)]

    def test_an_empty_argument_list_is_not_swapped_for_the_command_line(
        self,
        made_with: list[object],
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("sys.argv", ["dvr-deliver", "a.mov", "b.mp4"])

        with pytest.raises(SystemExit) as stop:
            main([])

        assert stop.value.code == 2
        assert made_with == []

    def test_progress_goes_to_stderr_plainly_and_every_command_line_when_verbose(
        self, made_with: list[object], logging_calls: list[dict[str, Any]]
    ) -> None:
        main([str(MASTER_PATH), str(OUT_PATH), "--profile", "simple"])
        main([str(MASTER_PATH), str(OUT_PATH), "--profile", "simple", "-v"])

        assert [call["level"] for call in logging_calls] == [logging.INFO, logging.DEBUG]
        assert {call["format"] for call in logging_calls} == {"%(message)s"}
        assert all(call["stream"] is sys.stderr for call in logging_calls)

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, made_with: list[object], logging_calls: list[dict[str, Any]]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["only-one-file.mov"])

        assert stop.value.code == 2
        assert made_with == []
        assert logging_calls == []


@pytest.fixture
def run_program(tmp_path: Path) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Runs the module as a program from the test's own folder, so nothing lands anywhere else."""

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}
        command = [sys.executable, "-B", "-m", "dvrkit.deliver_cli", *args]
        return subprocess.run(
            command, capture_output=True, text=True, env=env, timeout=60, check=False, cwd=tmp_path
        )

    return run


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_master_that_is_not_there_ends_with_status_two_and_the_reason(
        self, tmp_path: Path, run_program: Callable[..., subprocess.CompletedProcess[str]]
    ) -> None:
        gone = tmp_path / "gone.mov"

        done = run_program(str(gone), str(tmp_path / "out.mp4"), "--profile", "simple")

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.splitlines()[-1] == f"dvr-deliver: master not found: {gone}"

    def test_nothing_is_written_when_the_master_is_not_there(
        self, tmp_path: Path, run_program: Callable[..., subprocess.CompletedProcess[str]]
    ) -> None:
        run_program(str(tmp_path / "gone.mov"), str(tmp_path / "out.mp4"), "--profile", "simple")

        assert list(tmp_path.iterdir()) == []

    def test_a_relative_master_is_looked_for_in_the_folder_the_command_runs_from(
        self, tmp_path: Path, run_program: Callable[..., subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_program("here.mov", "out.mp4", "--profile", "simple")

        assert done.returncode == 2
        assert done.stderr.splitlines()[-1] == "dvr-deliver: master not found: here.mov"
        assert list(tmp_path.iterdir()) == []

    def test_a_missing_argument_ends_with_status_two_and_the_usage(
        self, run_program: Callable[..., subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_program("only-one-file.mov")

        assert done.returncode == 2
        assert done.stderr.startswith("usage: dvr-deliver ")
        assert "the platforms profile writes a folder of its own" in done.stderr

    def test_the_help_ends_with_status_zero(
        self, run_program: Callable[..., subprocess.CompletedProcess[str]]
    ) -> None:
        done = run_program("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: dvr-deliver ")
        assert done.stderr == ""
