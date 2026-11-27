"""The command line frame: command table, dispatch, exit statuses and what a refusal shows."""

from __future__ import annotations

import argparse
import io
import logging
import re
from collections.abc import Callable, Iterator
from typing import TextIO

import pytest
from dramakit import cli
from dramakit.cli import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    Command,
    CommandLine,
    chosen_command,
    configure_logging,
    escape_unencodable,
    refuse,
)
from dramakit.errors import DataFileError, DramaError
from dramakit.subject import Unavailable
from dramakit.toolchain import plugin_version

Invoke = Callable[..., tuple[int, str, str]]


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """configure_logging replaces the root handlers; the other tests need theirs back."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def say_hello(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    out.write(f"hello {args.word}\n")
    err.write("a note\n")
    return EXIT_OK


def configure_hello(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("word")
    parser.set_defaults(handler=say_hello)


def configure_raising(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "error", choices=["drama", "data", "unavailable", "value", "os", "runtime", "key"]
    )

    def raise_it(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        raise {
            "drama": DramaError("drama broke\x1b[31m\nsecond line"),
            "data": DataFileError("data file broke"),
            "unavailable": Unavailable("narration is not written yet"),
            "value": ValueError("value broke"),
            "os": FileNotFoundError("no such file"),
            "runtime": RuntimeError("a bug"),
            "key": KeyError("missing"),
        }[args.error]

    parser.set_defaults(handler=raise_it)


def configure_refuse_with_accent(parser: argparse.ArgumentParser) -> None:
    def raise_it(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        raise DramaError("caf\N{LATIN SMALL LETTER E WITH ACUTE}")

    parser.set_defaults(handler=raise_it)


def configure_status(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("status", type=int)
    parser.set_defaults(handler=lambda args, out, err: args.status)


def configure_without_handler(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--flag", action="store_true")


COMMANDS = (
    Command("hello", "say hello to a word", configure_hello),
    Command("fail", "raise an error on request", configure_raising),
    Command("status", "end with a status", configure_status),
    Command("orphan", "has no handler", configure_without_handler),
)


@pytest.fixture
def invoke() -> Invoke:
    """Runs the test command line and returns the status with what went to out and err."""

    def run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = CommandLine("dramakit", COMMANDS).run(argv, out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def noting() -> tuple[CommandLine, list[str]]:
    """The test commands and one more that notes each time it is set up."""
    set_up: list[str] = []

    def configure_noted(parser: argparse.ArgumentParser) -> None:
        set_up.append("noted")

    noted = Command("noted", "notes that it was set up", configure_noted)
    return CommandLine("dramakit", [*COMMANDS, noted]), set_up


class TestChosenCommand:
    @pytest.mark.parametrize(
        ("argv", "chosen"),
        [
            (["hello", "world"], "hello"),
            (["-v", "hello"], "hello"),
            (["--verbose", "status", "3"], "status"),
            (["-v", "-v", "hello"], "hello"),
        ],
    )
    def test_the_first_word_after_the_verbose_flag_names_the_command(
        self, argv: list[str], chosen: str
    ) -> None:
        assert chosen_command(argv, ["hello", "status"]) == chosen

    @pytest.mark.parametrize(
        "argv",
        [[], ["-v"], ["nothing", "hello"], ["--help"], ["-h", "hello"], ["--verb", "hello"]],
        ids=["empty", "flag alone", "unknown first", "help", "help first", "abbreviated flag"],
    )
    def test_without_a_plain_command_name_none_is_chosen(self, argv: list[str]) -> None:
        assert chosen_command(argv, ["hello", "status"]) is None


class TestCommand:
    @pytest.mark.parametrize("name", ["rules", "check-all", "a1", "x"])
    def test_a_lower_case_name_is_accepted(self, name: str) -> None:
        assert Command(name, "does a thing", configure_hello).name == name

    @pytest.mark.parametrize(
        "name",
        [
            "",
            "Rules",
            "1rules",
            "rules list",
            "rules_list",
            "-x",
            "r\N{LATIN SMALL LETTER E WITH ACUTE}gles",
            "rules\n",
        ],
        ids=[
            "empty",
            "capital",
            "digit first",
            "space",
            "underscore",
            "dash first",
            "accent",
            "newline",
        ],
    )
    def test_any_other_name_is_refused(self, name: str) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(f"a command name is lower case words joined by dashes, got {name!r}"),
        ):
            Command(name, "does a thing", configure_hello)

    @pytest.mark.parametrize("summary", ["", "  ", "\n"])
    def test_a_blank_summary_is_refused(self, summary: str) -> None:
        with pytest.raises(ValueError, match="summary of command rules must be a non-empty text"):
            Command("rules", summary, configure_hello)


class TestCommandLineConstruction:
    def test_it_needs_a_command(self) -> None:
        with pytest.raises(ValueError, match="a command line needs at least one command"):
            CommandLine("dramakit", [])

    def test_names_are_unique(self) -> None:
        twin = Command("hello", "another", configure_hello)

        with pytest.raises(
            ValueError, match=re.escape("command names must be unique, got ['hello', 'hello']")
        ):
            CommandLine("dramakit", [COMMANDS[0], twin])

    @pytest.mark.parametrize("prog", ["", " "])
    def test_the_program_needs_a_name(self, prog: str) -> None:
        with pytest.raises(ValueError, match="prog must be a non-empty text"):
            CommandLine(prog, COMMANDS)

    def test_the_help_documents_the_exit_statuses(self) -> None:
        text = " ".join(CommandLine("dramakit", COMMANDS).parser().format_help().split())

        assert "Exit status: 0 nothing failed, 1 a check failed" in text
        assert "2 the command could not run" in text

    def test_the_help_explains_the_verbose_flag(self) -> None:
        text = " ".join(CommandLine("dramakit", COMMANDS).parser().format_help().split())

        assert "-v, --verbose log every step to stderr" in text

    def test_a_command_shows_its_summary_in_its_own_help(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            CommandLine("dramakit", COMMANDS).parser().parse_args(["hello", "--help"])

        assert caught.value.code == EXIT_OK
        assert "say hello to a word" in capsys.readouterr().out

    def test_the_version_is_the_one_in_the_manifest(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            CommandLine("dramakit", COMMANDS).parser().parse_args(["--version"])

        assert caught.value.code == EXIT_OK
        assert capsys.readouterr().out == f"dramakit {plugin_version()}\n"

    def test_a_version_that_cannot_be_read_is_a_usage_error_that_says_why(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def unreadable() -> str:
            raise DataFileError("the plugin manifest gives no version")

        monkeypatch.setattr(cli, "plugin_version", unreadable)

        with pytest.raises(SystemExit) as caught:
            CommandLine("dramakit", COMMANDS).parser().parse_args(["--version"])

        assert caught.value.code == EXIT_USAGE
        assert capsys.readouterr() == (
            "",
            "dramakit: cannot read the version: the plugin manifest gives no version\n",
        )

    @pytest.mark.parametrize("command", COMMANDS, ids=[command.name for command in COMMANDS])
    def test_the_help_lists_every_command_with_its_summary(self, command: Command) -> None:
        text = CommandLine("dramakit", COMMANDS).parser().format_help()

        assert "dramakit" in text
        assert command.name in text
        assert command.summary in text


class TestRun:
    def test_a_command_gets_its_arguments_and_both_streams(self, invoke: Invoke) -> None:
        assert invoke("hello", "world") == (EXIT_OK, "hello world\n", "a note\n")

    @pytest.mark.parametrize("status", [0, 1, 2, 7])
    def test_the_status_of_the_handler_is_the_exit_status(
        self, invoke: Invoke, status: int
    ) -> None:
        assert invoke("status", str(status))[0] == status

    def test_an_unknown_command_is_a_usage_error(
        self, invoke: Invoke, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            invoke("nothing")

        assert caught.value.code == EXIT_USAGE
        assert "invalid choice: 'nothing'" in capsys.readouterr().err

    def test_a_missing_command_is_a_usage_error(self, invoke: Invoke) -> None:
        with pytest.raises(SystemExit) as caught:
            invoke()

        assert caught.value.code == EXIT_USAGE

    def test_a_missing_argument_is_a_usage_error(
        self, invoke: Invoke, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            invoke("hello")

        assert caught.value.code == EXIT_USAGE
        assert "the following arguments are required: word" in capsys.readouterr().err

    def test_a_command_without_a_handler_is_a_programming_error(self, invoke: Invoke) -> None:
        with pytest.raises(DramaError, match="command orphan sets no handler for its arguments"):
            invoke("orphan")

    @pytest.mark.parametrize(
        ("kind", "message"),
        [
            ("data", "data file broke"),
            ("unavailable", "narration is not written yet"),
            ("value", "value broke"),
            ("os", "no such file"),
        ],
    )
    def test_an_expected_error_ends_the_run_with_status_two_and_a_message(
        self, invoke: Invoke, kind: str, message: str
    ) -> None:
        assert invoke("fail", kind) == (EXIT_USAGE, "", f"dramakit: {message}\n")

    def test_the_message_is_one_clean_line(self, invoke: Invoke) -> None:
        assert invoke("fail", "drama") == (
            EXIT_USAGE,
            "",
            "dramakit: drama broke?[31m second line\n",
        )

    @pytest.mark.parametrize("kind", ["runtime", "key"])
    def test_a_bug_is_not_hidden(self, invoke: Invoke, kind: str) -> None:
        with pytest.raises((RuntimeError, KeyError)):
            invoke("fail", kind)

    def test_without_the_flag_only_errors_are_logged(self, invoke: Invoke) -> None:
        invoke("hello", "world")

        assert logging.getLogger().level == logging.ERROR

    def test_the_flag_before_the_command_turns_debug_logging_on(self, invoke: Invoke) -> None:
        invoke("-v", "hello", "world")

        assert logging.getLogger().level == logging.DEBUG

    def test_a_refusal_is_logged_when_asked_for(
        self, invoke: Invoke, capsys: pytest.CaptureFixture[str]
    ) -> None:
        invoke("-v", "fail", "value")

        assert "INFO dramakit.cli: dramakit refused to run: value broke" in capsys.readouterr().err

    def test_a_character_the_output_cannot_encode_does_not_end_the_run(self) -> None:
        raw_out, raw_err = io.BytesIO(), io.BytesIO()
        out = io.TextIOWrapper(raw_out, encoding="ascii")
        err = io.TextIOWrapper(raw_err, encoding="ascii")

        status = CommandLine("dramakit", COMMANDS).run(
            ["hello", "caf\N{LATIN SMALL LETTER E WITH ACUTE}"], out, err
        )
        out.flush()
        err.flush()

        assert status == EXIT_OK
        assert raw_out.getvalue() == b"hello caf\\xe9\n"

    def test_a_refusal_naming_such_a_character_reaches_the_error_stream(self) -> None:
        raw_err = io.BytesIO()
        err = io.TextIOWrapper(raw_err, encoding="ascii")
        failing = Command("fail", "always refuses", configure_refuse_with_accent)

        status = CommandLine("dramakit", [failing]).run(["fail"], io.StringIO(), err)
        err.flush()

        assert status == EXIT_USAGE
        assert raw_err.getvalue() == b"dramakit: caf\\xe9\n"

    def test_the_details_of_a_refusal_are_logged_with_the_traceback_when_asked_for(
        self, invoke: Invoke, capsys: pytest.CaptureFixture[str]
    ) -> None:
        invoke("-v", "fail", "value")

        logged = capsys.readouterr().err
        assert "DEBUG dramakit.cli: details of the refusal" in logged
        assert "ValueError: value broke" in logged

    def test_a_run_sets_up_only_the_command_it_names(
        self, noting: tuple[CommandLine, list[str]]
    ) -> None:
        line, set_up = noting

        status = line.run(["hello", "world"], io.StringIO(), io.StringIO())

        assert (status, set_up) == (EXIT_OK, [])

    def test_a_run_whose_command_cannot_be_told_plainly_sets_up_every_command(
        self, noting: tuple[CommandLine, list[str]]
    ) -> None:
        line, set_up = noting

        # argparse takes `--verb` for `--verbose`, so the run still works.
        status = line.run(["--verb", "hello", "world"], io.StringIO(), io.StringIO())

        assert (status, set_up) == (EXIT_OK, ["noted"])

    def test_the_parser_asked_for_no_run_has_every_command(
        self, noting: tuple[CommandLine, list[str]]
    ) -> None:
        line, set_up = noting

        line.parser()

        assert set_up == ["noted"]

    def test_exit_statuses_are_the_documented_ones(self) -> None:
        assert (EXIT_OK, EXIT_FAILED, EXIT_USAGE) == (0, 1, 2)


class TestRefuse:
    def test_it_writes_one_line_to_the_error_stream_and_returns_usage(self) -> None:
        err = io.StringIO()

        assert refuse("tool", err, ValueError("bad\tinput")) == EXIT_USAGE
        assert err.getvalue() == "tool: bad input\n"


class TestEscapeUnencodable:
    def test_a_character_the_stream_cannot_encode_is_written_escaped(self) -> None:
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii")

        escape_unencodable(stream)
        stream.write("caf\N{LATIN SMALL LETTER E WITH ACUTE}")
        stream.flush()

        assert raw.getvalue() == b"caf\\xe9"

    def test_without_it_the_same_write_fails(self) -> None:
        stream = io.TextIOWrapper(io.BytesIO(), encoding="ascii")

        with pytest.raises(UnicodeEncodeError):
            stream.write("caf\N{LATIN SMALL LETTER E WITH ACUTE}")

    def test_a_stream_that_is_not_a_text_wrapper_is_left_alone(self) -> None:
        stream = io.StringIO()

        escape_unencodable(stream)
        stream.write("caf\N{LATIN SMALL LETTER E WITH ACUTE}")

        assert stream.getvalue() == "caf\N{LATIN SMALL LETTER E WITH ACUTE}"


class TestConfigureLogging:
    def test_verbose_shows_debug_lines_on_stderr_in_the_house_format(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_logging(verbose=True)

        logging.getLogger("dramakit.probe").debug("step %d", 3)

        assert capsys.readouterr().err == "DEBUG dramakit.probe: step 3\n"

    def test_quiet_shows_errors_only(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(verbose=False)

        logging.getLogger("dramakit.probe").warning("hidden")
        logging.getLogger("dramakit.probe").error("shown")

        assert capsys.readouterr().err == "ERROR dramakit.probe: shown\n"
