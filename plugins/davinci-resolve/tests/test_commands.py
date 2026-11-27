"""Running external programs: the text that comes back and the errors that say what broke."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import dvrkit
import pytest
from dvrkit.commands import CommandError, run_captured, run_text, run_with_closed_stdin
from dvrkit.errors import ResolveError
from resolve_fakes.runner import ScriptedRunner

NO_NUMBERS = [True, False, "5", None]
SOURCE_FOLDER = Path(dvrkit.__file__).resolve().parents[1]
# The grandchild reports how many bytes it can read from its standard input.
COUNT_INPUT = "import sys; sys.stdout.write(str(len(sys.stdin.buffer.read())))"
# The child runs the helper while input is waiting on its own standard input, like a shell loop.
RUN_WITH_INPUT_WAITING = (
    "import sys; from dvrkit.commands import run_with_closed_stdin; "
    f"done = run_with_closed_stdin([sys.executable, '-c', {COUNT_INPUT!r}], "
    "capture_output=True, timeout=30, check=True); sys.stdout.buffer.write(done.stdout)"
)


class BytesRunner:
    """A stand-in for subprocess.run that answers with bytes, like a program printing video."""

    def __init__(
        self, stdout: bytes = b"", stderr: bytes = b"", failure: Exception | None = None
    ) -> None:
        self.answer = subprocess.CompletedProcess([], 0, stdout=stdout, stderr=stderr)
        self.failure = failure
        self.calls: list[tuple[Sequence[str], dict[str, object]]] = []

    def __call__(
        self, command: Sequence[str], **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((command, kwargs))
        if self.failure is not None:
            raise self.failure
        return self.answer


class TestOutput:
    def test_stdout_comes_back_as_text(self) -> None:
        assert run_text(["ps"], run=ScriptedRunner("one\ntwo\n")) == "one\ntwo\n"

    def test_the_call_is_bounded_and_checked_and_the_command_is_frozen(self) -> None:
        runner = ScriptedRunner("ok")

        run_text(["ss", "-ltn"], timeout=2.5, run=runner)

        ((command, kwargs),) = runner.calls
        assert command == ("ss", "-ltn")
        assert kwargs["timeout"] == 2.5
        assert kwargs["check"] is True
        assert kwargs["capture_output"] is True

    def test_a_short_time_limit_applies_unless_one_is_given(self) -> None:
        runner = ScriptedRunner("ok")

        run_text(["ps"], run=runner)

        assert runner.calls[0][1]["timeout"] == 5.0

    def test_output_that_is_not_text_is_decoded_leniently(self) -> None:
        writer = "import sys; sys.stdout.buffer.write(b'ok \\xd0\\x9f \\xff\\xfe')"

        text = run_text([sys.executable, "-c", writer])

        cyrillic_pe = chr(0x41F)
        assert text.startswith(f"ok {cyrillic_pe} ")


class TestFailures:
    def test_a_non_zero_exit_says_which_program_and_what_it_wrote(self) -> None:
        failure = subprocess.CalledProcessError(1, ["xwininfo"], stderr="unable to open display\n")

        with pytest.raises(
            CommandError, match=r"xwininfo failed \(unable to open display\)"
        ) as caught:
            run_text(["xwininfo"], run=ScriptedRunner(failure=failure))

        assert caught.value.ran is True
        assert caught.value.program == "xwininfo"

    @pytest.mark.parametrize("stderr", ["", "  \n", None], ids=["empty", "blank", "none"])
    def test_a_silent_failure_falls_back_to_the_exit_code(self, stderr: str | None) -> None:
        failure = subprocess.CalledProcessError(7, ["ss"], stderr=stderr)

        with pytest.raises(CommandError, match=r"ss failed \(exit code 7\)"):
            run_text(["ss"], run=ScriptedRunner(failure=failure))

    def test_a_missing_program_did_not_run(self) -> None:
        with pytest.raises(CommandError, match=r"ffprobe could not run") as caught:
            run_text(
                ["ffprobe", "-version"], run=ScriptedRunner(failure=FileNotFoundError("ffprobe"))
            )

        assert caught.value.ran is False

    def test_a_program_that_hangs_did_not_finish(self) -> None:
        hang = subprocess.TimeoutExpired(["ps"], 5)

        with pytest.raises(CommandError, match=r"ps could not run .*timed out") as caught:
            run_text(["ps"], run=ScriptedRunner(failure=hang))

        assert caught.value.ran is False

    def test_a_real_failing_program_is_reported_with_its_message(self) -> None:
        fail = "import sys; sys.stderr.write('boom'); sys.exit(3)"

        with pytest.raises(CommandError, match=r"failed \(boom\)"):
            run_text([sys.executable, "-c", fail])

    def test_callers_that_catch_resolve_errors_catch_these_too(self) -> None:
        with pytest.raises(ResolveError):
            run_text(["nothing"], run=ScriptedRunner(failure=OSError("gone")))


class TestArguments:
    def test_an_empty_command_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            run_text([])

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
    def test_a_timeout_that_is_not_a_positive_number_is_refused(self, timeout: float) -> None:
        runner = ScriptedRunner("never")

        with pytest.raises(ValueError, match="timeout"):
            run_text(["ps"], timeout=timeout, run=runner)

        assert runner.calls == []

    @pytest.mark.parametrize("timeout", NO_NUMBERS, ids=repr)
    def test_a_timeout_that_is_no_number_is_refused_and_named(self, timeout: object) -> None:
        runner = ScriptedRunner("never")

        with pytest.raises(ValueError, match=r"^timeout\b"):
            run_text(["ps"], timeout=timeout, run=runner)  # type: ignore[arg-type]

        assert runner.calls == []


class TestFailureReason:
    def test_only_the_last_three_lines_of_a_long_message_are_kept(self) -> None:
        lines = "\n".join(f"line {number}" for number in range(7))
        failure = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=lines)

        with pytest.raises(CommandError) as caught:
            run_text(["ffmpeg"], run=ScriptedRunner(failure=failure))

        assert str(caught.value) == "ffmpeg failed (line 4 | line 5 | line 6)"

    def test_a_message_of_exactly_three_lines_is_kept_whole(self) -> None:
        failure = subprocess.CalledProcessError(1, ["ffmpeg"], stderr="a\nb\nc\n")

        with pytest.raises(CommandError, match=r"failed \(a \| b \| c\)"):
            run_text(["ffmpeg"], run=ScriptedRunner(failure=failure))

    def test_blank_lines_do_not_count_as_lines(self) -> None:
        failure = subprocess.CalledProcessError(1, ["ffmpeg"], stderr="\nfirst\n\n  \nsecond\n\n")

        with pytest.raises(CommandError, match=r"failed \(first \| second\)"):
            run_text(["ffmpeg"], run=ScriptedRunner(failure=failure))


class TestCaptured:
    def test_stdout_stays_bytes_and_stderr_becomes_text(self) -> None:
        runner = BytesRunner(stdout=bytes(range(256)), stderr="warning Ж".encode())

        captured = run_captured(["ffmpeg"], timeout=60, run=runner)

        assert captured.stdout == bytes(range(256))
        assert captured.stderr == "warning Ж"

    def test_stderr_that_is_not_text_is_decoded_leniently(self) -> None:
        captured = run_captured(["ffmpeg"], timeout=60, run=BytesRunner(stderr=b"ok \xff\xfe end"))

        assert captured.stderr.startswith("ok ")
        assert captured.stderr.endswith(" end")

    def test_the_call_is_bounded_and_checked_and_the_command_is_frozen(self) -> None:
        runner = BytesRunner()

        run_captured(["ffmpeg", "-i", "in.mov"], timeout=12.5, run=runner)

        ((command, kwargs),) = runner.calls
        assert command == ("ffmpeg", "-i", "in.mov")
        assert kwargs == {"capture_output": True, "timeout": 12.5, "check": True}

    def test_a_real_program_can_print_binary_data_and_a_report(self) -> None:
        writer = "import sys; sys.stdout.buffer.write(b'\\x00\\xff'); sys.stderr.write('done')"

        captured = run_captured([sys.executable, "-c", writer], timeout=30)

        assert (captured.stdout, captured.stderr) == (b"\x00\xff", "done")

    def test_a_non_zero_exit_says_which_program_and_what_it_wrote(self) -> None:
        failure = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"No such file\n")

        with pytest.raises(CommandError, match=r"ffmpeg failed \(No such file\)") as caught:
            run_captured(["ffmpeg"], timeout=60, run=BytesRunner(failure=failure))

        assert caught.value.ran is True
        assert caught.value.program == "ffmpeg"

    @pytest.mark.parametrize("stderr", [b"", b"  \n", None], ids=["empty", "blank", "none"])
    def test_a_silent_failure_falls_back_to_the_exit_code(self, stderr: bytes | None) -> None:
        failure = subprocess.CalledProcessError(9, ["ffmpeg"], stderr=stderr)

        with pytest.raises(CommandError, match=r"ffmpeg failed \(exit code 9\)"):
            run_captured(["ffmpeg"], timeout=60, run=BytesRunner(failure=failure))

    def test_a_missing_program_did_not_run(self) -> None:
        with pytest.raises(CommandError, match="ffmpeg could not run") as caught:
            run_captured(["ffmpeg"], timeout=60, run=BytesRunner(failure=FileNotFoundError("x")))

        assert caught.value.ran is False

    def test_a_program_that_hangs_did_not_finish(self) -> None:
        hang = subprocess.TimeoutExpired(["ffmpeg"], 60)

        with pytest.raises(CommandError, match=r"ffmpeg could not run .*timed out") as caught:
            run_captured(["ffmpeg"], timeout=60, run=BytesRunner(failure=hang))

        assert caught.value.ran is False

    def test_an_empty_command_is_refused(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            run_captured([], timeout=60)

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
    def test_a_timeout_that_is_not_a_positive_number_is_refused(self, timeout: float) -> None:
        runner = BytesRunner()

        with pytest.raises(ValueError, match="timeout"):
            run_captured(["ffmpeg"], timeout=timeout, run=runner)

        assert runner.calls == []

    @pytest.mark.parametrize("timeout", NO_NUMBERS, ids=repr)
    def test_a_timeout_that_is_no_number_is_refused_and_named(self, timeout: object) -> None:
        runner = BytesRunner()

        with pytest.raises(ValueError, match=r"^timeout\b"):
            run_captured(["ffmpeg"], timeout=timeout, run=runner)  # type: ignore[arg-type]

        assert runner.calls == []

    def test_the_time_limit_has_no_default(self) -> None:
        with pytest.raises(TypeError):
            run_captured(["ffmpeg"])  # type: ignore[call-arg]


class TestClosedStdin:
    def test_the_program_gets_no_input_even_when_the_caller_has_some(self) -> None:
        environment = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}

        outcome = subprocess.run(
            [sys.executable, "-c", RUN_WITH_INPUT_WAITING],
            input=b"one\ntwo\n",
            capture_output=True,
            timeout=60,
            check=True,
            env=environment,
        )

        assert outcome.stdout == b"0"

    def test_it_hands_back_what_the_program_wrote_and_raises_on_a_failure(self) -> None:
        done = run_with_closed_stdin(
            [sys.executable, "-c", "print('ok')"], capture_output=True, timeout=30, check=True
        )

        assert done.stdout == b"ok\n"
        with pytest.raises(subprocess.CalledProcessError) as caught:
            run_with_closed_stdin(
                [sys.executable, "-c", "raise SystemExit(3)"],
                capture_output=True,
                timeout=30,
                check=True,
            )
        assert caught.value.returncode == 3

    def test_the_output_is_left_alone_when_the_caller_does_not_ask_for_it(self) -> None:
        done = run_with_closed_stdin(
            [sys.executable, "-c", "pass"], capture_output=False, timeout=30, check=True
        )

        assert done.stdout is None
        assert done.stderr is None

    def test_a_failure_is_handed_back_when_the_caller_does_not_ask_for_an_error(self) -> None:
        done = run_with_closed_stdin(
            [sys.executable, "-c", "raise SystemExit(3)"],
            capture_output=True,
            timeout=30,
            check=False,
        )

        assert done.returncode == 3

    def test_a_program_that_runs_past_the_time_limit_is_stopped(self) -> None:
        with pytest.raises(subprocess.TimeoutExpired):
            run_with_closed_stdin(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                capture_output=True,
                timeout=0.3,
                check=True,
            )

    def test_it_can_stand_in_for_subprocess_run_in_run_captured(self) -> None:
        captured = run_captured(
            [sys.executable, "-c", "import sys; sys.stderr.write('done')"],
            timeout=30,
            run=run_with_closed_stdin,
        )

        assert captured.stderr == "done"
