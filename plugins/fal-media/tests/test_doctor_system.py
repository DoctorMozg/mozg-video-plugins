"""The doctor's look at the machine: Python, Claude Code, FFmpeg and the key of the environment."""

from __future__ import annotations

import pytest
from fal_doctor_docs import FFMPEG_OK, FFPROBE_OK, FakeRunner, clean_runner, printed
from fal_seen_docs import FAL_KEY
from falkit.doctor_finding import Finding
from falkit.doctor_system import (
    MIN_CLAUDE,
    claude_finding,
    key_finding,
    program_finding,
    python_finding,
)
from falkit.fetch_process import ToolError, ToolMissingError


def claude_says(stdout: str, returncode: int = 0, stderr: str = "") -> Finding:
    runner = FakeRunner({"claude": printed(stdout, returncode, stderr)})
    return claude_finding(runner)


def tool_finding(runner: FakeRunner, name: str = "ffprobe", *, needed: bool = True) -> Finding:
    return program_finding(runner, name, needed=needed, reason="it is used for the files.")


class TestPython:
    @pytest.mark.parametrize("version", [(3, 11, 0), (3, 12, 3), (3, 14, 0), (4, 0, 0)])
    def test_python_3_11_or_newer_is_ok(self, version: tuple[int, int, int]) -> None:
        found = python_finding(version)

        assert (found.check, found.status, found.fix) == ("python", "ok", "")
        assert found.detail == f"Python {version[0]}.{version[1]}.{version[2]}"

    @pytest.mark.parametrize("version", [(3, 10, 99), (3, 9, 2), (3, 0, 0), (2, 7, 18)])
    def test_an_older_python_fails_and_says_what_to_install(
        self, version: tuple[int, int, int]
    ) -> None:
        found = python_finding(version)

        assert found.status == "fail"
        assert "is older than 3.11" in found.detail
        assert "python3" in found.fix


class TestClaude:
    @pytest.mark.parametrize(
        "stdout",
        [
            "2.1.295 (Claude Code)",
            "2.1.305",
            "2.2.0",
            "3.0.0",
            "2.1.1000 (Claude Code)",
            "v2.1.400\n",
        ],
    )
    def test_the_minimum_version_or_newer_is_ok(self, stdout: str) -> None:
        found = claude_says(stdout)

        assert (found.status, found.fix) == ("ok", "")
        assert found.detail.startswith("Claude Code ")

    @pytest.mark.parametrize("stdout", ["2.1.294 (Claude Code)", "2.0.999", "1.9.9", "0.2.1"])
    def test_an_older_version_fails_and_says_how_to_update(self, stdout: str) -> None:
        found = claude_says(stdout)

        assert found.status == "fail"
        assert "is older than 2.1.295" in found.detail
        assert "claude update" in found.fix

    def test_the_versions_are_compared_as_numbers_and_not_as_texts(self) -> None:
        assert claude_says("2.1.1000").status == "ok"
        assert claude_says("2.10.0").status == "ok"
        assert claude_says("2.1.29").status == "fail"

    def test_only_the_version_is_shown_of_what_the_program_printed(self) -> None:
        found = claude_says("2.1.305\x1b[31m rm -rf / <script>")

        assert found.detail == "Claude Code 2.1.305"

    @pytest.mark.parametrize(
        ("stdout", "returncode", "stderr"),
        [("hello", 0, ""), ("", 0, ""), ("2.1.305", 1, "boom"), ("", 127, "not found")],
        ids=["no number", "no output", "exit status 1", "exit status 127"],
    )
    def test_a_version_that_cannot_be_read_is_a_warning(
        self, stdout: str, returncode: int, stderr: str
    ) -> None:
        found = claude_says(stdout, returncode, stderr)

        assert found.status == "warn"
        assert found.detail.startswith("cannot read the version of Claude Code")
        assert "2.1.295" in found.fix

    @pytest.mark.parametrize(
        "error",
        [
            ToolMissingError("claude is not installed or is not on PATH"),
            ToolError("claude did not finish within 10 s"),
        ],
        ids=["missing", "timeout"],
    )
    def test_a_program_that_cannot_run_is_a_warning(self, error: ToolError) -> None:
        found = claude_finding(FakeRunner({"claude": error}))

        assert found.status == "warn"
        assert str(error) in found.detail

    def test_it_asks_for_the_version_with_an_argument_list(self) -> None:
        runner = clean_runner()

        claude_finding(runner)

        assert runner.calls == [("claude", "--version")]

    def test_the_minimum_is_the_one_the_design_names(self) -> None:
        assert MIN_CLAUDE == (2, 1, 295)


class TestPrograms:
    def test_a_tool_that_runs_shows_the_first_line_of_its_version(self) -> None:
        found = tool_finding(clean_runner())

        assert (found.check, found.status, found.fix) == ("ffprobe", "ok", "")
        assert found.detail == FFPROBE_OK

    def test_a_tool_that_prints_nothing_still_counts_as_running(self) -> None:
        found = tool_finding(FakeRunner({"ffprobe": printed("")}))

        assert (found.status, found.detail) == ("ok", "ffprobe runs")

    def test_it_asks_with_the_version_flag(self) -> None:
        runner = clean_runner()

        tool_finding(runner, "ffmpeg", needed=False)

        assert runner.calls == [("ffmpeg", "-version")]

    @pytest.mark.parametrize(("needed", "status"), [(True, "fail"), (False, "warn")])
    def test_a_missing_tool_fails_when_it_is_needed_and_warns_when_it_is_not(
        self, needed: bool, status: str
    ) -> None:
        found = tool_finding(FakeRunner({}), needed=needed)

        assert found.status == status
        assert found.detail == "ffprobe is not installed or is not on PATH"
        assert "FFmpeg" in found.fix
        assert "it is used for the files." in found.fix

    def test_a_tool_that_exits_with_an_error_does_not_run(self) -> None:
        found = tool_finding(FakeRunner({"ffprobe": printed("", 1, "error while loading libs")}))

        assert found.status == "fail"
        assert found.detail == "ffprobe does not run: error while loading libs"

    def test_a_tool_that_exits_with_an_error_and_no_words_is_named_by_its_status(self) -> None:
        found = tool_finding(FakeRunner({"ffprobe": printed("", 3)}))

        assert found.detail == "ffprobe does not run: exit status 3"

    def test_a_tool_that_does_not_finish_in_time_is_a_problem(self) -> None:
        found = tool_finding(
            FakeRunner({"ffprobe": ToolError("ffprobe did not finish within 30 s")})
        )

        assert (found.status, found.detail) == ("fail", "ffprobe did not finish within 30 s")

    def test_what_the_tool_prints_is_folded_and_cut(self) -> None:
        line = FFMPEG_OK.replace("version", "\x1b[31mversion") + " x" * 200
        found = tool_finding(FakeRunner({"ffmpeg": printed(line)}), "ffmpeg", needed=False)

        assert "\x1b" not in found.detail
        assert len(found.detail) <= 100


class TestKey:
    @pytest.mark.parametrize("env", [{}, {"FAL_KEY": ""}, {"FAL_KEY": "   "}, {"OTHER": "x"}])
    def test_a_key_that_is_not_there_is_ok(self, env: dict[str, str]) -> None:
        found = key_finding(env)

        assert (found.check, found.status, found.fix) == ("key", "ok", "")

    def test_a_missing_key_is_never_a_failure_and_the_detail_points_at_the_sign_in(self) -> None:
        found = key_finding({})

        assert found.status == "ok"
        assert found.detail == "FAL_KEY is not in the environment; the sign-in shows in /mcp"

    @pytest.mark.parametrize("value", [FAL_KEY, f"  {FAL_KEY}  ", "k9q7z3w1:s8v6b4n2m0"])
    def test_a_key_in_the_environment_is_a_warning_that_never_repeats_it(self, value: str) -> None:
        found = key_finding({"FAL_KEY": value})

        assert found.status == "warn"
        assert "FAL_KEY is set in the environment" in found.detail
        assert value.strip() not in repr(found)
        assert "Bash" in found.fix
        assert "takes no key" in found.fix
