"""What the pubkit command line has in common: exit statuses, log set-up, refusals, dispatch."""

from __future__ import annotations

import argparse
import io
import logging
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from pubkit.errors import PubError, Unavailable
from pubkit.strict_json import read_json_file
from pubkit.text import one_line
from pubkit.validate import require_text

LOG = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
# A file that this tool did not generate is never replaced.
EXIT_EXISTS = 3

Handler = Callable[[argparse.Namespace, TextIO, TextIO], int]
MANIFEST = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"
_COMMAND_NAME = re.compile(r"[a-z][a-z0-9-]*")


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


def plugin_version(manifest: Path = MANIFEST) -> str:
    """The version the plugin manifest gives, which is the version of pubkit."""
    data = read_json_file(manifest, "the plugin manifest")
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise PubError(f"the plugin manifest {manifest} gives no version")
    return version


class _ShowVersion(argparse.Action):
    def __init__(self, option_strings: Sequence[str], dest: str, help: str | None = None) -> None:
        super().__init__(option_strings, dest, nargs=0, help=help)

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: object,
        option_string: str | None = None,
    ) -> None:
        sys.stdout.write(f"{parser.prog} {plugin_version()}\n")
        parser.exit(EXIT_OK)


def configure_logging(verbose: bool) -> None:
    # Expected failures are reported by the tool itself, so only bugs and -v reach stderr.
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )


def escape_unencodable(stream: TextIO) -> None:
    # A message can quote a file, and a character the stream cannot encode must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


class CommandLine:
    """The parser and the dispatch of one program made of commands."""

    def __init__(self, prog: str, commands: Sequence[Command]) -> None:
        require_text(prog, "prog")
        names = [command.name for command in commands]
        if not names or len(set(names)) != len(names):
            raise ValueError(f"a command line needs unique command names, got {names}")
        self._prog = prog
        self._commands = tuple(commands)

    def parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog=self._prog,
            description="Exit status: 0 nothing failed, 1 a check failed (with --strict, a "
            "warning too), 2 the command could not run.",
        )
        parser.add_argument(
            "--version", action=_ShowVersion, help="print the plugin version and stop"
        )
        parser.add_argument("-v", "--verbose", action="store_true", help="log every step")
        commands = parser.add_subparsers(dest="command", required=True, metavar="command")
        for command in self._commands:
            leaf = commands.add_parser(
                command.name, help=command.summary, description=command.summary
            )
            command.configure(leaf)
        return parser

    def run(self, argv: Sequence[str], out: TextIO, err: TextIO) -> int:
        """Runs one command; `out` gets the answer, `err` the reason when it could not run."""
        args = self.parser().parse_args(argv)
        configure_logging(args.verbose)
        escape_unencodable(out)
        escape_unencodable(err)
        handler: Handler | None = getattr(args, "handler", None)
        if handler is None:
            raise PubError(f"command {args.command} sets no handler for its arguments")
        try:
            return handler(args, out, err)
        except (PubError, Unavailable, ValueError, OSError) as error:
            LOG.info("%s refused to run: %s", self._prog, error)
            LOG.debug("details of the refusal", exc_info=True)
            err.write(f"{self._prog}: {one_line(str(error))}\n")
            return EXIT_USAGE
