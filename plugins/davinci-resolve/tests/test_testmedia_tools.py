"""Running ffmpeg and ffprobe: what is passed on, what comes back and how a failure is told."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

import pytest
from dvrkit.commands import Captured, CommandError
from dvrkit.testmedia_kinds import ClipError
from dvrkit.testmedia_tools import run_media_tool
from testmedia_fakes import FakePrograms, failed

LOGGER = "dvrkit.testmedia_tools"


@pytest.fixture
def programs(tmp_path: Path) -> FakePrograms:
    return FakePrograms(tmp_path)


@pytest.fixture
def argv(tmp_path: Path) -> list[str]:
    return ["ffmpeg", "-nostdin", str(tmp_path / "out.mp4")]


class TestRunningAProgram:
    def test_the_command_and_the_time_limit_reach_the_runner(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        run_media_tool(argv, 12.5, programs, "make out.mp4")

        assert programs.calls == [tuple(argv)]
        assert programs.kwargs[0]["timeout"] == 12.5

    def test_what_the_program_wrote_comes_back(self, tmp_path: Path) -> None:
        programs = FakePrograms(tmp_path)
        programs.probe_stdout = b'{"streams": []}'
        command = ["ffprobe", str(tmp_path / "a.mp4")]

        assert run_media_tool(command, 5, programs, "read a.mp4") == Captured(
            b'{"streams": []}', ""
        )

    def test_a_program_that_succeeds_is_not_logged(
        self, programs: FakePrograms, argv: list[str], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)

        run_media_tool(argv, 5, programs, "make out.mp4")

        assert caplog.records == []


class TestAFailure:
    @pytest.mark.parametrize(
        ("program", "task"), [("ffmpeg", "make out.mp4"), ("ffprobe", "read out.mp4")]
    )
    def test_the_message_names_the_program_the_task_and_the_last_words_of_the_program(
        self, programs: FakePrograms, tmp_path: Path, program: str, task: str
    ) -> None:
        programs.ffmpeg_error = programs.ffprobe_error = failed([program], "progress\nDisk full")

        with pytest.raises(ClipError) as raised:
            run_media_tool([program, str(tmp_path / "out.mp4")], 5, programs, task)

        assert (
            str(raised.value)
            == f"{program} could not {task}: {program} failed (progress | Disk full)"
        )

    def test_a_program_that_cannot_run_is_not_a_program_that_failed(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = FileNotFoundError(2, "No such file or directory: 'ffmpeg'")

        with pytest.raises(
            ClipError, match=re.escape("ffmpeg could not make out.mp4: ffmpeg could not run")
        ):
            run_media_tool(argv, 5, programs, "make out.mp4")

    def test_the_error_of_the_command_is_kept_as_the_cause(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = failed(["ffmpeg"], "boom")

        with pytest.raises(ClipError) as raised:
            run_media_tool(argv, 5, programs, "make out.mp4")

        assert isinstance(raised.value.__cause__, CommandError)
        assert "boom" in str(raised.value.__cause__)

    def test_a_very_long_line_of_the_program_is_cut(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = failed(["ffmpeg"], "x" * 100_000)

        with pytest.raises(ClipError) as raised:
            run_media_tool(argv, 5, programs, "make out.mp4")

        assert len(str(raised.value)) < 300
        assert str(raised.value).endswith("…")

    def test_a_failure_is_logged_as_a_warning_with_the_task(
        self,
        programs: FakePrograms,
        argv: list[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        programs.ffmpeg_error = failed(["ffmpeg"], "Disk full")

        with pytest.raises(ClipError):
            run_media_tool(argv, 5, programs, "make out.mp4")

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, "ffmpeg could not make out.mp4: ffmpeg failed (Disk full)")
        ]


class TestATimeout:
    def test_the_message_says_how_long_the_program_had(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 2.5)

        with pytest.raises(ClipError) as raised:
            run_media_tool(argv, 2.5, programs, "make out.mp4")

        assert str(raised.value) == "ffmpeg took longer than 2.5 s to make out.mp4"

    def test_the_error_of_the_command_is_kept_as_the_cause(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 2.5)

        with pytest.raises(ClipError) as raised:
            run_media_tool(argv, 2.5, programs, "make out.mp4")

        assert isinstance(raised.value.__cause__, CommandError)

    def test_a_whole_number_of_seconds_has_no_decimals(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 30)

        with pytest.raises(ClipError, match=r"longer than 30 s to"):
            run_media_tool(argv, 30.0, programs, "make out.mp4")

    def test_a_timeout_is_logged_as_a_warning(
        self,
        programs: FakePrograms,
        argv: list[str],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 2.5)

        with pytest.raises(ClipError):
            run_media_tool(argv, 2.5, programs, "make out.mp4")

        assert [record.levelno for record in caplog.records] == [logging.WARNING]


class TestCallerErrors:
    @pytest.mark.parametrize("task", ["", "   ", None, 5, b"read"])
    def test_a_task_that_is_no_text_is_refused(
        self, programs: FakePrograms, argv: list[str], task: object
    ) -> None:
        with pytest.raises(ValueError, match="task must be a non-empty text"):
            run_media_tool(argv, 5, programs, task)  # type: ignore[arg-type]

    def test_an_empty_command_is_refused(self, programs: FakePrograms) -> None:
        with pytest.raises(ValueError, match="the command must not be empty"):
            run_media_tool([], 5, programs, "make out.mp4")

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "5", None])
    def test_a_time_limit_that_is_no_positive_number_is_refused(
        self, programs: FakePrograms, argv: list[str], timeout: object
    ) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            run_media_tool(argv, timeout, programs, "make out.mp4")  # type: ignore[arg-type]

    def test_nothing_runs_when_the_call_is_refused(
        self, programs: FakePrograms, argv: list[str]
    ) -> None:
        with pytest.raises(ValueError, match="timeout"):
            run_media_tool(argv, 0, programs, "make out.mp4")

        assert programs.calls == []
