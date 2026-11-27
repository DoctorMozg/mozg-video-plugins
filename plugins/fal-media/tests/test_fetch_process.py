"""The runner of media tools: what it hands back, and what it makes of a program that fails."""

from __future__ import annotations

import errno
import logging
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest
from fal_fetch_docs import FakeRunner, probed
from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.fetch_process import (
    ProcessResult,
    SubprocessRunner,
    ToolError,
    ToolMissingError,
    require_tools,
)

RUNNER = SubprocessRunner()
PYTHON = os.path.basename(sys.executable)
DENIED = re.escape(os.strerror(errno.EACCES))


def python(code: str, *arguments: str) -> list[str]:
    return [sys.executable, "-c", code, *arguments]


@pytest.fixture
def open_stdin() -> Iterator[None]:
    """Standard input of this process becomes a pipe nobody writes to, so a reader would block."""
    reader, writer = os.pipe()
    saved = os.dup(0)
    os.dup2(reader, 0)
    try:
        yield
    finally:
        os.dup2(saved, 0)
        for descriptor in (reader, writer, saved):
            os.close(descriptor)


class TestRunning:
    def test_what_the_program_printed_comes_back_with_its_status(self) -> None:
        code = "import sys; print('out'); sys.stderr.write('err'); sys.exit(3)"

        assert RUNNER.run(python(code), 20) == ProcessResult(3, "out\n", "err")

    @pytest.mark.usefixtures("open_stdin")
    def test_a_program_that_reads_its_input_finds_it_closed(self) -> None:
        result = RUNNER.run(python("import sys; print(repr(sys.stdin.read()))"), 5)

        assert result.stdout == "''\n"

    def test_an_argument_with_shell_characters_arrives_as_it_was_written(self) -> None:
        wild = "a; echo hi && $HOME `id` > /dev/null"

        result = RUNNER.run(python("import sys; print(sys.argv[1])", wild), 20)

        assert result.stdout == wild + "\n"

    def test_output_that_is_not_utf8_is_decoded_with_replacement_characters(self) -> None:
        code = "import sys; sys.stdout.buffer.write(b'a\\xffb'); sys.stderr.buffer.write(b'\\xfe')"

        result = RUNNER.run(python(code), 20)

        assert (result.stdout, result.stderr) == (
            "a\N{REPLACEMENT CHARACTER}b",
            "\N{REPLACEMENT CHARACTER}",
        )


class TestFailing:
    def test_a_program_that_runs_too_long_is_stopped_and_named(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_process")

        with pytest.raises(ToolError, match=rf"^{re.escape(PYTHON)} did not finish within 0\.3 s"):
            RUNNER.run(python("import time; time.sleep(30)"), 0.3)

        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    def test_a_program_that_is_not_installed_is_a_setup_problem(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_process")

        with pytest.raises(
            ToolMissingError, match=r"^no-such-media-tool is not on the PATH of this run"
        ):
            RUNNER.run(["/opt/none/no-such-media-tool", "-version"], 20)

        assert [r.levelno for r in caplog.records] == [logging.WARNING]

    def test_the_limit_in_the_message_has_no_trailing_zero(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def too_slow(*args: object, **kwargs: object) -> NoReturn:
            raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=30.0)

        monkeypatch.setattr(subprocess, "run", too_slow)

        with pytest.raises(ToolError, match=r"^ffprobe did not finish within 30 s$"):
            RUNNER.run(["ffprobe", "-version"], 30.0)

    def test_a_missing_tool_is_also_a_tool_error(self) -> None:
        assert issubclass(ToolMissingError, ToolError)

    def test_a_file_that_cannot_be_run_is_a_tool_error_with_the_reason(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_process")
        plain = tmp_path / "plain.txt"
        plain.write_text("not a program", encoding="utf-8")

        with pytest.raises(
            ToolError, match=rf"^plain\.txt could not be started: .*{DENIED}"
        ) as caught:
            RUNNER.run([str(plain)], 20)

        assert not isinstance(caught.value, ToolMissingError)
        assert [r.levelno for r in caplog.records] == [logging.WARNING]


class TestArguments:
    @pytest.mark.parametrize("args", [[], "ffprobe -version", ["ffprobe", 5], [None], (), b"x"])
    def test_arguments_that_are_not_a_list_of_texts_are_refused(self, args: object) -> None:
        with pytest.raises(ValueError, match="args must be a non-empty list of texts"):
            RUNNER.run(args, 20)  # type: ignore[arg-type]

    @pytest.mark.parametrize("timeout", [0, -1, "5", None, True, float("nan"), float("inf")])
    def test_a_time_limit_that_is_not_a_positive_number_is_refused(self, timeout: object) -> None:
        with pytest.raises(ValueError, match="timeout must be a positive number"):
            RUNNER.run(python("pass"), timeout)  # type: ignore[arg-type]


class TestRequiringTools:
    def test_every_tool_is_asked_for_its_version_in_order_with_the_probe_time_limit(self) -> None:
        runner = FakeRunner(probed(""), probed(""))

        require_tools(runner, ["ffprobe", "ffmpeg"])

        assert runner.calls == [
            (("ffprobe", "-version"), PROBE_TIMEOUT_SECONDS),
            (("ffmpeg", "-version"), PROBE_TIMEOUT_SECONDS),
        ]

    def test_a_tool_that_fails_is_named_with_what_it_printed_and_the_rest_are_not_asked(
        self,
    ) -> None:
        runner = FakeRunner(probed("", 127, "error while loading shared libraries: libx.so"))

        with pytest.raises(ToolError, match=r"^ffprobe does not run: error while loading shared"):
            require_tools(runner, ["ffprobe", "ffmpeg"])

        assert [call[0][0] for call in runner.calls] == ["ffprobe"]

    @pytest.mark.parametrize("status", [1, 3, 127, 255, -9, -11])
    def test_a_tool_that_says_nothing_is_described_by_its_exit_status_even_after_a_signal(
        self, status: int
    ) -> None:
        runner = FakeRunner(probed("", status, ""))

        with pytest.raises(ToolError, match=rf"^ffprobe does not run: exit status {status}$"):
            require_tools(runner, ["ffprobe"])

    def test_what_a_failing_tool_printed_is_folded_to_one_short_line(self) -> None:
        runner = FakeRunner(probed("", 1, "first line\n\x1b[31mred\n" + "x" * 500))

        with pytest.raises(ToolError) as caught:
            require_tools(runner, ["ffprobe"])

        message = str(caught.value)
        assert "\n" not in message
        assert "\x1b" not in message
        assert message.endswith("...")
        assert len(message) < 300

    def test_a_tool_that_is_not_installed_is_a_setup_problem_and_passes_through(self) -> None:
        runner = FakeRunner(ToolMissingError("ffprobe is not installed or is not on PATH"))

        with pytest.raises(ToolMissingError, match="ffprobe is not installed"):
            require_tools(runner, ["ffprobe"])

    @pytest.mark.parametrize("names", [[], (), "ffprobe", ""])
    def test_names_that_are_not_a_list_of_tools_are_refused(self, names: object) -> None:
        runner = FakeRunner()

        with pytest.raises(ValueError, match="names must be a non-empty list of tool names"):
            require_tools(runner, names)  # type: ignore[arg-type]

        assert runner.calls == []
