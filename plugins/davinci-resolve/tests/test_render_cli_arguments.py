"""The dvr-render arguments: what is required, what is refused and what a flag defaults to."""

from __future__ import annotations

import pytest
from dvrkit.render_cli import build_parser
from dvrkit.render_plan import DEFAULT_MIN_FREE_GIB
from dvrkit.renders import DEFAULT_TIMEOUT_S


class TestArguments:
    @pytest.mark.parametrize(
        ("argv", "missing"),
        [([], "command"), (["plan"], "timeline"), (["run"], "timeline")],
    )
    def test_what_is_needed_is_asked_for(
        self, argv: list[str], missing: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(argv)

        assert stopped.value.code == 2
        assert f"the following arguments are required: {missing}" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("value", "reason"),
        [
            ("abc", "not a number of seconds: 'abc'"),
            ("0", "must be above 0 and at most 3600 seconds, got '0'"),
            ("-5", "must be above 0 and at most 3600 seconds, got '-5'"),
            ("nan", "must be above 0 and at most 3600 seconds, got 'nan'"),
            ("inf", "must be above 0 and at most 3600 seconds, got 'inf'"),
            ("3601", "must be above 0 and at most 3600 seconds, got '3601'"),
        ],
    )
    def test_a_timeout_that_is_no_usable_number_of_seconds_is_a_usage_error(
        self, value: str, reason: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(["run", "cut", "--timeout", value])

        assert stopped.value.code == 2
        assert reason in capsys.readouterr().err

    def test_the_space_to_keep_free_defaults_to_the_planners(self) -> None:
        assert build_parser().parse_args(["plan", "cut"]).min_free_gib == DEFAULT_MIN_FREE_GIB

    def test_the_timeout_defaults_to_the_renderers_and_may_be_an_hour(self) -> None:
        parse = build_parser().parse_args

        assert parse(["run", "cut"]).timeout == DEFAULT_TIMEOUT_S
        assert parse(["run", "cut", "--timeout", "3600"]).timeout == 3600.0

    @pytest.mark.parametrize(
        "argv",
        [
            ["-v", "plan", "cut"],
            ["plan", "cut", "-v"],
            ["-v", "run", "cut"],
            ["run", "cut", "-v"],
            ["-v", "status"],
            ["status", "-v"],
        ],
    )
    def test_verbose_counts_before_or_after_the_command(self, argv: list[str]) -> None:
        assert build_parser().parse_args(argv).verbose is True

    def test_the_run_is_quiet_unless_asked(self) -> None:
        assert build_parser().parse_args(["plan", "cut"]).verbose is False

    def test_the_help_states_the_exit_statuses(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(["--help"])

        helped = " ".join(capsys.readouterr().out.split())
        assert stopped.value.code == 0
        assert "0 nothing failed, 1 the run or a check of the master failed" in helped
        assert "2 the command could not run (nothing was rendered), 86 a dialog" in helped
