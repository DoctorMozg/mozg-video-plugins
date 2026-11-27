"""The vendored ffmpeg runner: limits, uniform errors, no stdin, no shell."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "contracts" / "mediarun" / "mediarun.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mediarun_source", SOURCE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mediarun = _load()


def python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


class TestSuccess:
    def test_both_streams_come_back_as_bytes_with_text_views(self) -> None:
        done = mediarun.run_tool(
            python("import sys; sys.stdout.buffer.write(b'\\xff ok'); sys.stderr.write('warn')"), 20
        )
        assert done.stdout == b"\xff ok"
        assert done.stdout_text == "� ok"
        assert done.stderr_text == "warn"

    def test_the_program_gets_no_stdin(self) -> None:
        done = mediarun.run_tool(python("import sys; print(len(sys.stdin.buffer.read()))"), 20)
        assert done.stdout_text.strip() == "0"

    def test_env_reaches_the_program(self) -> None:
        code = "import os; print(os.environ['MEDIARUN_PROBE'])"
        done = mediarun.run_tool(python(code), 20, env={"MEDIARUN_PROBE": "seen"})
        assert done.stdout_text.strip() == "seen"

    def test_no_shell_runs_the_arguments(self) -> None:
        done = mediarun.run_tool([*python("import sys; print(sys.argv[1])"), "a; echo b"], 20)
        assert done.stdout_text.strip() == "a; echo b"


class TestFailures:
    def test_a_non_zero_exit_names_the_program_code_and_stderr_tail(self) -> None:
        code = "import sys; sys.stderr.write('one\\ntwo\\nthree\\nfour\\n'); sys.exit(3)"
        with pytest.raises(mediarun.ToolError) as caught:
            mediarun.run_tool(python(code), 20)
        error = caught.value
        assert (error.kind, error.returncode, error.ran) == ("exit", 3, True)
        assert str(error).endswith("failed with exit code 3: two | three | four")
        assert error.stderr.startswith("one")

    def test_a_silent_failure_still_says_something(self) -> None:
        with pytest.raises(mediarun.ToolError, match="exit code 1: no message"):
            mediarun.run_tool(python("import sys; sys.exit(1)"), 20)

    def test_a_slow_program_is_stopped_and_the_limit_is_named(self) -> None:
        with pytest.raises(mediarun.ToolError, match=r"did not finish within 0\.5 s") as caught:
            mediarun.run_tool(python("import time; time.sleep(30)"), 0.5)
        assert (caught.value.kind, caught.value.ran) == ("timeout", False)

    def test_a_missing_program_is_told_apart(self) -> None:
        with pytest.raises(mediarun.ToolError, match="nope-tool is not on the PATH") as caught:
            mediarun.run_tool(["/no/such/dir/nope-tool", "-i", "x"], 5)
        assert caught.value.kind == "missing"

    def test_a_program_that_cannot_start_is_told_apart(self, tmp_path: Path) -> None:
        script = tmp_path / "broken"
        script.write_text("#!/nonexistent/interpreter\n")
        script.chmod(0o755)
        with pytest.raises(mediarun.ToolError, match="could not be started") as caught:
            mediarun.run_tool([str(script)], 5)
        assert caught.value.kind == "start"

    def test_the_injected_runner_may_report_stderr_as_text(self) -> None:
        def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
            raise subprocess.CalledProcessError(2, argv, stderr="bad input\n")

        with pytest.raises(mediarun.ToolError, match="exit code 2: bad input"):
            mediarun.run_tool(["ffmpeg"], 5, run=fake)


class TestStderrTail:
    @staticmethod
    def failing(raw: bytes) -> str:
        code = f"import sys; sys.stderr.buffer.write({raw!r}); sys.exit(1)"
        with pytest.raises(mediarun.ToolError) as caught:
            mediarun.run_tool(python(code), 20)
        return str(caught.value).split("exit code 1: ", 1)[1]

    @pytest.mark.parametrize(
        "separator",
        [pytest.param(b"\r\n", id="CR LF"), pytest.param(b"\r", id="lone CR")],
    )
    def test_progress_lines_end_at_either_line_ending(self, separator: bytes) -> None:
        raw = separator.join([b"frame=1", b"frame=2", b"frame=3", b"Conversion failed!"])
        assert self.failing(raw + separator) == "frame=2 | frame=3 | Conversion failed!"

    def test_bytes_that_are_not_utf8_are_replaced_not_raised(self) -> None:
        tail = self.failing(b"bad \xff\xfe name\nGone\n")
        assert tail == "bad \ufffd\ufffd name | Gone"

    def test_an_empty_stderr_has_no_tail(self) -> None:
        assert mediarun.stderr_tail("") == ""
        assert mediarun.stderr_tail("\r\n\r\n  \n") == ""

    def test_a_single_overlong_line_is_cut_to_the_limit(self) -> None:
        tail = mediarun.stderr_tail("x" * (mediarun.LINE_CHARS * 3))
        assert tail == "x" * mediarun.LINE_CHARS


class TestInput:
    @pytest.mark.parametrize(
        "argv", [[], "ffmpeg -i x", ["ffmpeg", 3]], ids=["empty", "text", "mixed"]
    )
    def test_argv_must_be_a_list_of_texts(self, argv: object) -> None:
        with pytest.raises(ValueError, match="argv must be a non-empty list of texts"):
            mediarun.run_tool(argv, 5)

    @pytest.mark.parametrize("limit", [0, -1, True, "5"], ids=["zero", "negative", "bool", "text"])
    def test_the_limit_must_be_a_positive_number(self, limit: object) -> None:
        with pytest.raises(ValueError, match="timeout_s must be a positive number"):
            mediarun.run_tool(["ffmpeg"], limit)
