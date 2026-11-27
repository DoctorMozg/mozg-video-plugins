"""What the dramakit command line has in common: exit statuses, log set-up, refusals, dispatch."""

from __future__ import annotations

import argparse
import io
import logging
import re
import sys
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import TextIO

from dramakit.errors import DataFileError, DramaError, Unavailable
from dramakit.text import one_line
from dramakit.toolchain import plugin_version
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

Handler = Callable[[argparse.Namespace, TextIO, TextIO], int]
_COMMAND_NAME = re.compile(r"[a-z][a-z0-9-]*")
# The program's flag before the command name; it takes no value, so the next word is the command.
_VERBOSE = ("-v", "--verbose")


@dataclass(frozen=True)
class Command:
    """A top-level command; `configure` adds its arguments and sets `handler` on each leaf."""

    name: str
    summary: str
    configure: Callable[[argparse.ArgumentParser], None]

    def __post_init__(self) -> None:
        if not _COMMAND_NAME.fullmatch(self.name):
            raise ValueError(
                f"a command name is lower case words joined by dashes, got {self.name!r}"
            )
        require_text(self.summary, f"summary of command {self.name}")


def chosen_command(argv: Sequence[str], names: Collection[str]) -> str | None:
    """The command an argument list runs, when it is plain enough to tell without the parser."""
    for argument in argv:
        if argument not in _VERBOSE:
            return argument if argument in names else None
    return None


class _ShowVersion(argparse.Action):
    """Prints the plugin version; it is read when asked for, so other commands never need it."""

    def __init__(self, option_strings: Sequence[str], dest: str, help: str | None = None) -> None:
        super().__init__(option_strings, dest, nargs=0, help=help)

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: object,
        option_string: str | None = None,
    ) -> None:
        try:
            version = plugin_version()
        except DataFileError as error:
            LOG.warning("cannot read the plugin version: %s", error)
            parser.exit(
                EXIT_USAGE, f"{parser.prog}: cannot read the version: {one_line(str(error))}\n"
            )
        sys.stdout.write(f"{parser.prog} {version}\n")
        parser.exit(EXIT_OK)


def configure_logging(verbose: bool) -> None:
    # Expected failures are reported by the tool itself, so only bugs and -v reach stderr.
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )


def refuse(prog: str, err: TextIO, error: Exception) -> int:
    """Says why the command could not run and returns the exit status for that."""
    err.write(f"{prog}: {one_line(str(error))}\n")
    return EXIT_USAGE


def escape_unencodable(stream: TextIO) -> None:
    # A message can quote a file, and a character the stream cannot encode must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


class CommandLine:
    """The parser and the dispatch of one program made of commands."""

    def __init__(self, prog: str, commands: Sequence[Command]) -> None:
        require_text(prog, "prog")
        names = [command.name for command in commands]
        if not names:
            raise ValueError("a command line needs at least one command")
        if len(set(names)) != len(names):
            raise ValueError(f"command names must be unique, got {names}")
        self._prog = prog
        self._commands = tuple(commands)

    def parser(self, argv: Sequence[str] | None = None) -> argparse.ArgumentParser:
        """The parser of every command; given a run's arguments, of the command they name alone."""
        names = [command.name for command in self._commands]
        chosen = None if argv is None else chosen_command(argv, names)
        parser = argparse.ArgumentParser(
            prog=self._prog,
            description="Exit status: 0 nothing failed, 1 a check failed (with --strict, a "
            "warning too), 2 the command could not run.",
        )
        parser.add_argument(
            "--version", action=_ShowVersion, help="print the plugin version and stop"
        )
        parser.add_argument(*_VERBOSE, action="store_true", help="log every step to stderr")
        commands = parser.add_subparsers(dest="command", required=True, metavar="command")
        # Setting up every command is a large share of a short run; help and a wrong name need all.
        for command in self._commands:
            if chosen in (None, command.name):
                leaf = commands.add_parser(
                    command.name, help=command.summary, description=command.summary
                )
                command.configure(leaf)
        return parser

    def run(self, argv: Sequence[str], out: TextIO, err: TextIO) -> int:
        """Runs one command; `out` gets the answer, `err` the reason when it could not run."""
        args = self.parser(argv).parse_args(argv)
        configure_logging(args.verbose)
        escape_unencodable(out)
        escape_unencodable(err)
        handler: Handler | None = getattr(args, "handler", None)
        if handler is None:
            raise DramaError(f"command {args.command} sets no handler for its arguments")
        try:
            return handler(args, out, err)
        # Unavailable: a command read a part of the package that its stage has not written yet.
        except (DramaError, Unavailable, ValueError, OSError) as error:
            LOG.info("%s refused to run: %s", self._prog, error)
            LOG.debug("details of the refusal", exc_info=True)
            return refuse(self._prog, err, error)
