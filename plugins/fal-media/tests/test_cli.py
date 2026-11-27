"""The falkit command line: how a command is found, run and ended, and what the shared parts do."""

from __future__ import annotations

import argparse
import io
import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO

import pytest
from falkit import cli
from falkit.allow_once_cli import AllowOnceCommand
from falkit.breaker_cli import BreakerCommand
from falkit.budget_cli import BudgetCommand
from falkit.cli import COMMANDS, build_parser, chosen_command, execute, main
from falkit.command import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_PENDING,
    EXIT_REFUSED,
    EXIT_SETUP,
    EXIT_USAGE,
    PROG,
    Command,
    configure_logging,
    refuse,
)
from falkit.doctor_cli import DoctorCommand
from falkit.drift_cli import ModelsCommand
from falkit.errors import FalError
from falkit.estimate_cli import EstimateCommand
from falkit.fetch_cli import FetchCommand
from falkit.inputs_cli import SchemaCommand
from falkit.journal_cli import JournalCommand
from falkit.judge_cli import JudgeCommand
from falkit.ledger_cli import LedgerCommand
from falkit.measure_cli import MeasureCommand
from falkit.media_cli import MediaCommand
from falkit.note_cli import NoteCommand
from falkit.orphans_cli import OrphansCommand
from falkit.plan_cli import PlanCommand
from falkit.prices_cli import PricesCommand
from falkit.recast_cli import RecastCommand
from falkit.review_cli import ReviewCommand
from falkit.review_page_cli import ReviewPageCommand
from falkit.run_cli import RunCommand
from falkit.settle_cli import SettleCommand
from falkit.upload_cli import UploadCommand
from falkit.write_cli import WriteCommand

SRC = Path(cli.__file__).resolve().parents[1]
# Runs `budget show` the way the launcher does, then prints the command modules the run loaded.
LOADED_BY_BUDGET = """
import contextlib, io, sys
sys.path.insert(0, sys.argv[1])
from falkit.cli import main
with contextlib.redirect_stdout(io.StringIO()):
    status = main(["budget", "show"])
print(status, *sorted(name for name in sys.modules if name.endswith("_cli")))
"""


class Toy:
    """A command that writes its word and then returns a status or raises what it was given."""

    name = "toy"
    summary = "writes a word and ends as told"

    def __init__(self, outcome: int | Exception = EXIT_OK) -> None:
        self.outcome = outcome
        self.calls: list[argparse.Namespace] = []

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("word")
        parser.add_argument("--twice", action="store_true")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        self.calls.append(args)
        out.write(f"{args.word}\n")
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Other(Toy):
    name = "other"
    summary = "is a second command"


class TestExitStatuses:
    def test_the_table_of_the_design_is_kept(self) -> None:
        assert (EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_REFUSED, EXIT_SETUP, EXIT_PENDING) == (
            0,
            1,
            2,
            3,
            4,
            75,
        )


class TestProgramName:
    def test_every_message_starts_with_the_name_the_plugin_ships_under(self) -> None:
        assert PROG == "falkit"


class TestConfigureLogging:
    @pytest.fixture
    def calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        recorded: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: recorded.append(kwargs))
        return recorded

    def test_only_errors_reach_stderr_unless_asked_otherwise(
        self, calls: list[dict[str, Any]]
    ) -> None:
        configure_logging(verbose=False)

        assert calls == [
            {
                "level": logging.ERROR,
                "format": "%(levelname)s %(name)s: %(message)s",
                "stream": sys.stderr,
            }
        ]

    def test_verbose_shows_every_step(self, calls: list[dict[str, Any]]) -> None:
        configure_logging(verbose=True)

        assert [call["level"] for call in calls] == [logging.DEBUG]


class TestRefuse:
    def test_the_reason_goes_to_the_error_stream_under_the_program_name(self) -> None:
        err = io.StringIO()

        status = refuse("falkit", err, ValueError("seconds must be positive"))

        assert status == EXIT_USAGE
        assert err.getvalue() == "falkit: seconds must be positive\n"

    def test_the_status_can_be_chosen(self) -> None:
        assert refuse("falkit", io.StringIO(), ValueError("x"), EXIT_SETUP) == EXIT_SETUP

    def test_an_error_without_a_message_names_its_class(self) -> None:
        err = io.StringIO()

        refuse("falkit", err, RuntimeError())

        assert err.getvalue() == "falkit: RuntimeError\n"

    def test_a_message_made_of_data_is_folded_to_one_printable_line(self) -> None:
        err = io.StringIO()

        refuse("falkit", err, ValueError("bad\nfile\x1b[31m name"))

        assert err.getvalue() == "falkit: bad file?[31m name\n"


class TestDefaultCommands:
    def test_the_shipped_commands_are_the_twenty_four_tools_in_order(self) -> None:
        commands = cli.default_commands()

        assert [(command.name, type(command)) for command in commands] == [
            ("estimate", EstimateCommand),
            ("plan", PlanCommand),
            ("recast", RecastCommand),
            ("schema", SchemaCommand),
            ("fetch", FetchCommand),
            ("review", ReviewCommand),
            ("run", RunCommand),
            ("judge", JudgeCommand),
            ("measure", MeasureCommand),
            ("review-page", ReviewPageCommand),
            ("upload", UploadCommand),
            ("media", MediaCommand),
            ("budget", BudgetCommand),
            ("ledger", LedgerCommand),
            ("journal", JournalCommand),
            ("orphans", OrphansCommand),
            ("settle", SettleCommand),
            ("breaker", BreakerCommand),
            ("allow-once", AllowOnceCommand),
            ("note", NoteCommand),
            ("write", WriteCommand),
            ("prices", PricesCommand),
            ("models", ModelsCommand),
            ("doctor", DoctorCommand),
        ]

    @pytest.mark.parametrize("name", list(COMMANDS))
    def test_each_name_of_the_table_is_the_name_its_command_carries(self, name: str) -> None:
        assert COMMANDS[name]().name == name

    @pytest.mark.parametrize(
        "argv",
        [
            ["budget", "show"],
            ["budget", "show", "--series", "tide", "--plan", "e01.json"],
            ["ledger", "show"],
            ["journal", "list"],
            ["journal", "stats"],
            ["journal", "stats", "--series", "films"],
            ["orphans"],
            ["settle", "call-1", "--usd", "1.5"],
            ["breaker", "reset"],
            ["note", "call-1", "--text", "seen on the dashboard"],
            ["prices"],
            ["models", "drift"],
            ["doctor"],
        ],
    )
    def test_the_parser_of_the_shipped_commands_finds_each_money_and_setup_tool(
        self, argv: list[str]
    ) -> None:
        args = build_parser(cli.default_commands()).parse_args(argv)

        assert args.command == argv[0]

    def test_the_parser_of_the_shipped_commands_finds_the_estimate_command(self) -> None:
        args = build_parser(cli.default_commands()).parse_args(["estimate", "--endpoint", "a/b"])

        assert (args.command, args.endpoint) == ("estimate", "a/b")

    @pytest.mark.parametrize("action", ["check", "next", "status"])
    def test_the_parser_of_the_shipped_commands_finds_each_plan_action(self, action: str) -> None:
        args = build_parser(cli.default_commands()).parse_args(["plan", action, "plan.json"])

        assert (args.command, args.plan_command, str(args.plan)) == ("plan", action, "plan.json")

    def test_the_parser_of_the_shipped_commands_finds_the_schema_command(self) -> None:
        args = build_parser(cli.default_commands()).parse_args(["schema", "a/b", "--template"])

        assert (args.command, args.endpoint, args.template) == ("schema", "a/b", True)

    def test_the_parser_of_the_shipped_commands_finds_the_fetch_command(
        self, tmp_path: Path
    ) -> None:
        args = build_parser(cli.default_commands()).parse_args(
            ["fetch", "call-1", "--out", str(tmp_path)]
        )

        assert (args.command, args.call, args.url, args.out) == ("fetch", "call-1", None, tmp_path)

    def test_the_parser_of_the_shipped_commands_finds_the_upload_command(
        self, tmp_path: Path
    ) -> None:
        clip = tmp_path / "clip.mp4"
        address = "https://upload.example/clip"

        args = build_parser(cli.default_commands()).parse_args(
            ["upload", str(clip), "--url", address]
        )

        assert (args.command, args.file, args.url) == ("upload", clip, address)


class TestChosenCommand:
    @pytest.mark.parametrize(
        ("argv", "chosen"),
        [
            (["budget", "show"], "budget"),
            (["-v", "budget", "show"], "budget"),
            (["--verbose", "judge", "--help"], "judge"),
            (["-v", "-v", "budget"], "budget"),
        ],
    )
    def test_the_first_word_after_the_verbose_flag_names_the_command(
        self, argv: list[str], chosen: str
    ) -> None:
        assert chosen_command(argv, COMMANDS) == chosen

    @pytest.mark.parametrize(
        "argv",
        [[], ["-v"], ["nope", "budget"], ["--help"], ["--version"], ["-h", "budget"], ["--verb"]],
        ids=["empty", "flag alone", "unknown first", "help", "version", "help first", "abbrev"],
    )
    def test_without_a_plain_command_name_none_is_chosen(self, argv: list[str]) -> None:
        assert chosen_command(argv, COMMANDS) is None


class TestShippedCommandLine:
    def test_the_help_lists_every_command_as_the_parser_of_all_of_them_does(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            main(["--help"])

        shown = capsys.readouterr().out
        assert caught.value.code == EXIT_OK
        assert shown == build_parser(cli.default_commands()).format_help()
        assert all(f"    {name} " in shown for name in COMMANDS)

    def test_an_unknown_name_is_the_usage_error_of_the_parser_of_every_command(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser(cli.default_commands()).parse_args(["-v", "nope"])
        expected = capsys.readouterr().err

        with pytest.raises(SystemExit) as caught:
            main(["-v", "nope"])

        assert caught.value.code == EXIT_USAGE
        assert capsys.readouterr().err == expected
        assert "invalid choice: 'nope' (choose from 'estimate', 'plan'," in expected

    @pytest.mark.parametrize("name", list(COMMANDS))
    def test_every_command_shows_its_help_when_it_is_built_alone(
        self, name: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            main([name, "--help"])

        assert caught.value.code == EXIT_OK
        assert capsys.readouterr().out.startswith(f"usage: {PROG} {name} ")

    def test_a_run_loads_the_code_of_its_own_command_and_of_no_other(self) -> None:
        # The fal_home fixture has pointed the home variables of this process at a throwaway folder.
        done = subprocess.run(
            [sys.executable, "-I", "-c", LOADED_BY_BUDGET, str(SRC)],
            capture_output=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )

        assert (done.returncode, done.stdout.split()) == (0, [str(EXIT_OK), "falkit.budget_cli"])


class TestBuildParser:
    def test_each_command_gets_its_own_arguments(self) -> None:
        args = build_parser([Toy(), Other()]).parse_args(["toy", "hello", "--twice"])

        assert (args.command, args.word, args.twice, args.verbose) == ("toy", "hello", True, False)

    def test_verbose_comes_before_the_command(self) -> None:
        args = build_parser([Toy()]).parse_args(["-v", "toy", "hello"])

        assert args.verbose is True

    def test_help_lists_every_command_with_its_summary(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            build_parser([Toy(), Other()]).parse_args(["--help"])

        shown = capsys.readouterr().out
        assert caught.value.code == 0
        assert shown.startswith(f"usage: {PROG} ")
        # Help text is wrapped to the terminal, so the words are compared without the line breaks.
        flat = " ".join(shown.split())
        assert "Nothing here calls the fal account: the only network traffic is the CDN" in flat
        assert "toy" in shown
        assert "writes a word and ends as told" in shown
        assert "is a second command" in shown

    def test_the_command_help_carries_the_summary_as_its_description(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser([Toy()]).parse_args(["toy", "--help"])

        shown = capsys.readouterr().out
        assert shown.startswith(f"usage: {PROG} toy ")
        assert "writes a word and ends as told" in shown

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            ([], "the following arguments are required: command"),
            (["nope"], "invalid choice: 'nope'"),
            (["toy"], "the following arguments are required: word"),
            (["toy", "a", "--bogus"], "unrecognized arguments: --bogus"),
        ],
    )
    def test_a_wrong_call_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            build_parser([Toy()]).parse_args(argv)

        assert caught.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err


class TestVersion:
    @pytest.fixture
    def version(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(cli, "plugin_version", lambda: "9.8.7")

    @pytest.mark.usefixtures("version")
    def test_it_prints_the_plugin_version_and_stops_before_any_command(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        toy = Toy()

        with pytest.raises(SystemExit) as caught:
            main(["--version"], [toy])

        assert caught.value.code == EXIT_OK
        assert capsys.readouterr().out == "falkit 9.8.7\n"
        assert toy.calls == []

    @pytest.fixture
    def failing_version(self, monkeypatch: pytest.MonkeyPatch) -> Callable[[Exception], None]:
        def install(error: Exception) -> None:
            def broken() -> str:
                raise error

            monkeypatch.setattr(cli, "plugin_version", broken)

        return install

    @pytest.mark.parametrize(
        "error",
        [
            FalError("the plugin manifest /x has no version"),
            FileNotFoundError("plugin manifest not found: /x"),
            ValueError("plugin manifest /x is not valid JSON"),
        ],
        ids=["no version", "no file", "not json"],
    )
    def test_an_unreadable_manifest_is_a_setup_problem_that_says_so(
        self,
        failing_version: Callable[[Exception], None],
        capsys: pytest.CaptureFixture[str],
        error: Exception,
    ) -> None:
        failing_version(error)

        with pytest.raises(SystemExit) as caught:
            main(["--version"], [Toy()])

        captured = capsys.readouterr()
        assert caught.value.code == EXIT_SETUP
        assert captured.out == ""
        assert captured.err == f"falkit: cannot read the version: {error}\n"

    def test_the_reason_is_folded_to_one_printable_line(
        self, failing_version: Callable[[Exception], None], capsys: pytest.CaptureFixture[str]
    ) -> None:
        failing_version(ValueError("bad\nmanifest\x1b[0m"))

        with pytest.raises(SystemExit):
            main(["--version"], [Toy()])

        assert capsys.readouterr().err == "falkit: cannot read the version: bad manifest?[0m\n"

    def test_the_failure_is_logged_as_a_warning(
        self, failing_version: Callable[[Exception], None], caplog: pytest.LogCaptureFixture
    ) -> None:
        failing_version(FalError("no version"))
        caplog.set_level(logging.WARNING, logger="falkit.cli")

        with pytest.raises(SystemExit):
            main(["--version"], [Toy()])

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, "cannot read the plugin version: no version")
        ]


class TestMain:
    @pytest.fixture(autouse=True)
    def quiet_logging(self, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
        asked: list[bool] = []
        monkeypatch.setattr(cli, "configure_logging", asked.append)
        return asked

    @pytest.mark.parametrize("status", [EXIT_OK, EXIT_FAILED, EXIT_REFUSED, EXIT_PENDING])
    def test_the_status_of_the_command_is_the_exit_status(self, status: int) -> None:
        assert main(["toy", "hello"], [Toy(status)]) == status

    def test_the_command_gets_its_arguments_and_the_real_streams(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        toy = Toy()

        main(["toy", "hello", "--twice"], [Other(), toy])

        assert capsys.readouterr().out == "hello\n"
        assert (toy.calls[0].word, toy.calls[0].twice) == ("hello", True)

    def test_the_command_named_on_the_line_is_the_one_that_runs(self) -> None:
        toy, other = Toy(), Other()

        main(["other", "x"], [toy, other])

        assert (len(toy.calls), len(other.calls)) == (0, 1)

    def test_verbose_switches_on_the_detailed_log(self, quiet_logging: list[bool]) -> None:
        main(["-v", "toy", "x"], [Toy()])
        main(["toy", "x"], [Toy()])

        assert quiet_logging == [True, False]

    def test_the_arguments_default_to_the_command_line_of_the_process(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["falkit", "toy", "from-argv"])
        toy = Toy()

        main(commands=[toy])

        assert toy.calls[0].word == "from-argv"

    def test_without_commands_given_the_shipped_ones_are_used(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        toy = Toy()
        monkeypatch.setattr(cli, "default_commands", lambda: (toy,))

        assert main(["toy", "x"]) == EXIT_OK
        assert len(toy.calls) == 1

    @pytest.fixture
    def built(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """Puts the two toy commands in place of the shipped ones and notes each one built."""
        names: list[str] = []

        def builder(kind: type[Toy]) -> Callable[[], Command]:
            def build() -> Command:
                names.append(kind.name)
                return kind()

            return build

        monkeypatch.setattr(cli, "COMMANDS", {"toy": builder(Toy), "other": builder(Other)})
        return names

    @pytest.mark.parametrize(
        "argv", [["other", "x"], ["-v", "other", "x"], ["--verbose", "other", "x"]]
    )
    def test_a_run_builds_only_the_shipped_command_it_names(
        self, built: list[str], argv: list[str]
    ) -> None:
        assert main(argv) == EXIT_OK
        assert built == ["other"]

    def test_a_run_whose_command_is_not_plain_to_see_builds_every_shipped_one(
        self, built: list[str]
    ) -> None:
        # argparse takes `--verb` for `--verbose`, so the run still works.
        assert main(["--verb", "other", "x"]) == EXIT_OK
        assert built == ["toy", "other"]

    def test_an_empty_command_line_is_a_usage_error_and_not_the_process_arguments(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["falkit", "toy", "from-argv"])
        toy = Toy()

        with pytest.raises(SystemExit) as caught:
            main([], [toy])

        assert caught.value.code == EXIT_USAGE
        assert toy.calls == []

    def test_an_explicit_empty_list_of_commands_is_not_replaced_by_the_shipped_ones(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        toy = Toy()
        monkeypatch.setattr(cli, "default_commands", lambda: (toy,))

        with pytest.raises(SystemExit) as caught:
            main(["toy", "x"], [])

        assert caught.value.code == EXIT_USAGE
        assert toy.calls == []


class TestExecute:
    def run_toy(self, outcome: int | Exception) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        args = argparse.Namespace(word="w")
        status = execute(Toy(outcome), args, out, err)
        return status, out.getvalue(), err.getvalue()

    def test_a_status_is_passed_on_with_the_output_untouched(self) -> None:
        assert self.run_toy(EXIT_PENDING) == (EXIT_PENDING, "w\n", "")

    def test_a_fal_error_is_a_failed_run_with_the_message_on_stderr(self) -> None:
        status, out, err = self.run_toy(FalError("the ledger is locked"))

        assert (status, out, err) == (EXIT_FAILED, "w\n", "falkit: the ledger is locked\n")

    @pytest.mark.parametrize(
        "error",
        [ValueError("plan.json is not valid JSON"), FileNotFoundError("plan not found: p.json")],
        ids=["value error", "os error"],
    )
    def test_a_bad_input_is_a_call_that_could_not_run(self, error: Exception) -> None:
        status, _, err = self.run_toy(error)

        assert (status, err) == (EXIT_USAGE, f"falkit: {error}\n")

    def test_a_bug_is_not_hidden(self) -> None:
        with pytest.raises(ZeroDivisionError):
            self.run_toy(ZeroDivisionError("a bug"))

    def test_the_two_outcomes_of_a_refusal_are_logged_as_warnings(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.cli")

        self.run_toy(FalError("one"))
        self.run_toy(ValueError("two"))

        assert [record.getMessage() for record in caplog.records] == [
            "toy failed: one",
            "toy could not run: two",
        ]

    def test_the_start_of_a_command_is_logged_as_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.cli")

        self.run_toy(EXIT_OK)

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.INFO, "running toy")
        ]
