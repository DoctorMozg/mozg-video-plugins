"""`falkit judge scan`: what it prints for a take, what it refuses, and its exit codes."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_recast_docs import Outcome
from fal_scan_docs import Clips, clips
from falkit.cli import build_parser, execute
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_SETUP, EXIT_USAGE
from falkit.config import SCAN_MAX_SECONDS
from falkit.fetch_process import (
    ProcessResult,
    ProcessRunner,
    SubprocessRunner,
    ToolError,
    ToolMissingError,
)
from falkit.judge_cli import JudgeCommand
from falkit.plan_sources import PlanSources


def run_scan(runner: ProcessRunner, *argv: str) -> Outcome:
    """Runs `falkit judge scan` with the given runner, the way the entry point would."""
    command = JudgeCommand(PlanSources(runner=lambda: runner))
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            args = build_parser([command]).parse_args(["judge", "scan", *argv])
        status = execute(command, args, out, err)
    except SystemExit as stop:
        return Outcome(int(str(stop.code)), out.getvalue(), err.getvalue())
    return Outcome(status, out.getvalue(), err.getvalue())


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@pytest.fixture
def scan_it() -> ProcessRunner:
    return SubprocessRunner()


@requires_ffmpeg
class TestWhatItPrints:
    def test_a_take_with_a_cut_is_told_with_frames_and_times(
        self, real: Clips, scan_it: ProcessRunner
    ) -> None:
        done = run_scan(scan_it, str(real.cut))

        assert done.status == EXIT_OK
        assert done.err == ""
        lines = done.out.splitlines()
        assert lines[0] == "scan of cut.mp4: 60 frames, 24.000 fps, 2.50 s"
        assert lines[1].startswith(
            "  cut between frames 30 and 31 (1.21 s to 1.25 s), a jump of 88."
        )
        assert lines[-1] == "thresholds: start-1 (data/motion_scan.json)"

    def test_a_calm_take_says_that_nothing_was_found(
        self, real: Clips, scan_it: ProcessRunner
    ) -> None:
        done = run_scan(scan_it, str(real.calm))

        assert done.status == EXIT_OK
        assert "no event: no cut, flash, black frames, freeze or bad start" in done.out

    @pytest.mark.parametrize(
        ("name", "words"),
        [
            ("flash", "flash at frame 31 (1.25 s)"),
            ("black", "black frames at frames 31 to 34 (1.25 s to 1.38 s)"),
            ("freeze", "freeze: the same picture over frames 25 to 40"),
            ("dark_start", "bad start: frames 1 to 8 (0.00 s to 0.29 s)"),
        ],
    )
    def test_each_kind_of_event_has_its_own_words(
        self, real: Clips, scan_it: ProcessRunner, name: str, words: str
    ) -> None:
        done = run_scan(scan_it, str(getattr(real, name)))

        assert words in done.out

    def test_the_json_form_names_the_file_the_events_and_the_thresholds(
        self, real: Clips, scan_it: ProcessRunner
    ) -> None:
        done = run_scan(scan_it, str(real.cut), "--json")

        document = json.loads(done.out)
        assert done.status == EXIT_OK
        assert document["file"] == str(real.cut)
        assert document["frames"] == 60
        assert document["fps"] == pytest.approx(24, abs=0.001)
        assert document["duration_s"] == pytest.approx(2.5, abs=0.01)
        assert [event["kind"] for event in document["events"]] == ["cut"]
        assert document["thresholds"]["version"] == "start-1"
        assert "UNTESTED" in document["thresholds"]["source"]
        assert "times" not in document

    def test_nothing_is_written_beside_the_take(self, real: Clips, scan_it: ProcessRunner) -> None:
        before = sorted(real.folder.iterdir())

        run_scan(scan_it, str(real.cut))
        run_scan(scan_it, str(real.cut), "--json")

        assert sorted(real.folder.iterdir()) == before


@requires_ffmpeg
class TestWhatItRefuses:
    def test_a_file_of_one_frame_is_a_picture_and_not_a_take(
        self, real: Clips, scan_it: ProcessRunner
    ) -> None:
        done = run_scan(scan_it, str(real.one_frame))

        assert done.status == EXIT_REFUSED
        assert "one.mp4 is a picture, not a video" in done.err

    def test_a_picture_is_not_a_take(self, scan_it: ProcessRunner) -> None:
        done = run_scan(scan_it, str(media().picture))

        assert done.status == EXIT_REFUSED
        assert "picture.png is a picture, not a video" in done.err
        assert done.out == ""

    def test_a_sound_is_not_a_take(self, scan_it: ProcessRunner) -> None:
        done = run_scan(scan_it, str(media().tone))

        assert done.status == EXIT_REFUSED
        assert "tone.wav is a sound, not a video" in done.err

    def test_a_file_that_is_not_there(self, scan_it: ProcessRunner, tmp_path: Path) -> None:
        done = run_scan(scan_it, str(tmp_path / "gone.mp4"))

        assert done.status == EXIT_REFUSED
        assert "gone.mp4 does not exist" in done.err

    def test_a_file_that_is_not_media(self, scan_it: ProcessRunner, tmp_path: Path) -> None:
        broken = tmp_path / "broken.mp4"
        broken.write_bytes(b"this is text, not a video" * 20)

        done = run_scan(scan_it, str(broken))

        assert done.status == EXIT_REFUSED
        assert "broken.mp4" in done.err

    def test_a_take_longer_than_the_scan_takes_on(
        self, scan_it: ProcessRunner, tmp_path: Path
    ) -> None:
        long = tmp_path / "long.mp4"
        subprocess.run(
            [
                *["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi"],
                *["-i", f"color=c=gray:s=64x64:r=1:d={int(SCAN_MAX_SECONDS) + 10}"],
                *["-c:v", "libx264", "-pix_fmt", "yuv420p", str(long)],
            ],
            check=True,
            timeout=60,
        )

        done = run_scan(scan_it, str(long))

        assert done.status == EXIT_REFUSED
        assert "long.mp4 lasts 130 s; a take is scanned up to 120 s" in done.err


class FfmpegFails:
    """ffprobe answers like the real one; ffmpeg itself is missing, or never finishes."""

    def __init__(self, fault: Exception) -> None:
        self._fault = fault
        self._real = SubprocessRunner()

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[0] == "ffmpeg" and "-version" not in args:
            raise self._fault
        return self._real.run(args, timeout)


@requires_ffmpeg
class TestWhatGoesWrong:
    def test_ffmpeg_that_is_not_installed_is_a_setup_problem(self, real: Clips) -> None:
        class Absent:
            def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
                if args[0] == "ffmpeg":
                    raise ToolMissingError("ffmpeg is not installed or is not on PATH")
                return SubprocessRunner().run(args, timeout)

        done = run_scan(Absent(), str(real.cut))

        assert done.status == EXIT_SETUP
        assert "ffmpeg is not installed" in done.err

    def test_ffmpeg_that_does_not_finish_in_time_is_an_error_with_its_reason(
        self, real: Clips
    ) -> None:
        done = run_scan(FfmpegFails(ToolError("ffmpeg did not finish within 180 s")), str(real.cut))

        assert done.status == EXIT_FAILED
        assert "ffmpeg did not finish within 180 s" in done.err
        assert done.out == ""


class TestTheCommandLine:
    def test_without_a_file_it_is_a_usage_error(self, scan_it: ProcessRunner) -> None:
        done = run_scan(scan_it)

        assert done.status == EXIT_USAGE
        assert "FILE" in done.err

    def test_judge_lists_scan_among_its_actions(self) -> None:
        command = JudgeCommand()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), pytest.raises(SystemExit):
            build_parser([command]).parse_args(["judge", "--help"])

        assert "scan" in out.getvalue()
        assert "a take scanned" in command.summary
