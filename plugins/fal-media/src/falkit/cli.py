"""The falkit command line: one parser, one subcommand for each tool of the plugin."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import TextIO

from falkit.command import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_SETUP,
    PROG,
    Command,
    configure_logging,
    refuse,
)
from falkit.config import plugin_version
from falkit.errors import FalError
from falkit.text import one_line

LOG = logging.getLogger(__name__)
# The program's flag before the command name; it takes no value, so the next word is the command.
_VERBOSE = ("-v", "--verbose")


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
        except (FalError, ValueError, OSError) as error:
            LOG.warning("cannot read the plugin version: %s", error)
            parser.exit(EXIT_SETUP, f"{PROG}: cannot read the version: {one_line(str(error))}\n")
        sys.stdout.write(f"{PROG} {version}\n")
        parser.exit(EXIT_OK)


# Each command's code is imported only when it is built: importing all of it took most of a run.
def _estimate() -> Command:
    from falkit.estimate_cli import EstimateCommand

    return EstimateCommand()


def _plan() -> Command:
    from falkit.plan_cli import PlanCommand

    return PlanCommand()


def _recast() -> Command:
    from falkit.recast_cli import RecastCommand

    return RecastCommand()


def _schema() -> Command:
    from falkit.inputs_cli import SchemaCommand

    return SchemaCommand()


def _fetch() -> Command:
    from falkit.fetch_cli import FetchCommand

    return FetchCommand()


def _review() -> Command:
    from falkit.review_cli import ReviewCommand

    return ReviewCommand()


def _judge() -> Command:
    from falkit.judge_cli import JudgeCommand

    return JudgeCommand()


def _measure() -> Command:
    from falkit.measure_cli import MeasureCommand

    return MeasureCommand()


def _run() -> Command:
    from falkit.run_cli import RunCommand

    return RunCommand()


def _review_page() -> Command:
    from falkit.review_page_cli import ReviewPageCommand

    return ReviewPageCommand()


def _upload() -> Command:
    from falkit.upload_cli import UploadCommand

    return UploadCommand()


def _media() -> Command:
    from falkit.media_cli import MediaCommand

    return MediaCommand()


def _budget() -> Command:
    from falkit.budget_cli import BudgetCommand

    return BudgetCommand()


def _ledger() -> Command:
    from falkit.ledger_cli import LedgerCommand

    return LedgerCommand()


def _journal() -> Command:
    from falkit.journal_cli import JournalCommand

    return JournalCommand()


def _orphans() -> Command:
    from falkit.orphans_cli import OrphansCommand

    return OrphansCommand()


def _settle() -> Command:
    from falkit.settle_cli import SettleCommand

    return SettleCommand()


def _breaker() -> Command:
    from falkit.breaker_cli import BreakerCommand

    return BreakerCommand()


def _allow_once() -> Command:
    from falkit.allow_once_cli import AllowOnceCommand

    return AllowOnceCommand()


def _note() -> Command:
    from falkit.note_cli import NoteCommand

    return NoteCommand()


def _prices() -> Command:
    from falkit.prices_cli import PricesCommand

    return PricesCommand()


def _models() -> Command:
    from falkit.drift_cli import ModelsCommand

    return ModelsCommand()


def _write() -> Command:
    from falkit.write_cli import WriteCommand

    return WriteCommand()


def _doctor() -> Command:
    from falkit.doctor_cli import DoctorCommand

    return DoctorCommand()


# In the order the help lists them, each key the name its command carries: planning and files
# first, then the money commands, then what fal and the setup report.
COMMANDS: Mapping[str, Callable[[], Command]] = {
    "estimate": _estimate,
    "plan": _plan,
    "recast": _recast,
    "schema": _schema,
    "fetch": _fetch,
    "review": _review,
    "run": _run,
    "judge": _judge,
    "measure": _measure,
    "review-page": _review_page,
    "upload": _upload,
    "media": _media,
    "budget": _budget,
    "ledger": _ledger,
    "journal": _journal,
    "orphans": _orphans,
    "settle": _settle,
    "breaker": _breaker,
    "allow-once": _allow_once,
    "note": _note,
    "write": _write,
    "prices": _prices,
    "models": _models,
    "doctor": _doctor,
}


def default_commands() -> tuple[Command, ...]:
    return tuple(build() for build in COMMANDS.values())


def chosen_command(argv: Sequence[str], names: Collection[str]) -> str | None:
    """The command an argument list runs, when it is plain enough to tell without the parser."""
    for argument in argv:
        if argument not in _VERBOSE:
            return argument if argument in names else None
    return None


def _commands_for(argv: Sequence[str]) -> tuple[Command, ...]:
    # Help, --version and a wrong name need every command, so their text stays as it was.
    chosen = chosen_command(argv, COMMANDS)
    return default_commands() if chosen is None else (COMMANDS[chosen](),)


def build_parser(commands: Sequence[Command]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Tools of the fal-media plugin. Nothing here calls the fal account: the only network"
            " traffic is the CDN download of fetch, the signed-address upload of upload, and the"
            " one download of the pinned face weights that measure and judge read."
        ),
    )
    parser.add_argument("--version", action=_ShowVersion, help="print the plugin version and stop")
    parser.add_argument(*_VERBOSE, action="store_true", help="log every step to stderr")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")
    for command in commands:
        sub = subparsers.add_parser(command.name, help=command.summary, description=command.summary)
        command.add_arguments(sub)
    return parser


# The commands that plan, spend or settle against the ledger name it before they run.
LEDGER_NOTICE_COMMANDS = frozenset({"plan", "run", "fetch", "recast", "settle", "budget"})


def _name_ledger(command: Command, err: TextIO) -> None:
    from falkit.ledger_notice import LedgerNotice

    try:
        for line in LedgerNotice(os.environ).lines():
            err.write(line + "\n")
    except (FalError, OSError, ValueError) as error:
        LOG.warning("%s: the ledger could not be named: %s", command.name, error)


def _pin_home() -> None:
    from falkit.cli_home import pin_current_session

    try:
        pin_current_session(os.environ)
    except (FalError, OSError) as error:
        LOG.warning("the data folder of this run could not be recorded for the hooks: %s", error)


def execute(command: Command, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    LOG.info("running %s", command.name)
    try:
        return command.run(args, out, err)
    except FalError as error:
        LOG.warning("%s failed: %s", command.name, error)
        return refuse(PROG, err, error, EXIT_FAILED)
    except (ValueError, OSError) as error:
        LOG.warning("%s could not run: %s", command.name, error)
        return refuse(PROG, err, error)


def main(argv: Sequence[str] | None = None, commands: Sequence[Command] | None = None) -> int:
    """Runs one command; without `commands`, only the shipped one the arguments name is built."""
    arguments = sys.argv[1:] if argv is None else argv
    available = _commands_for(arguments) if commands is None else commands
    args = build_parser(available).parse_args(arguments)
    configure_logging(args.verbose)
    chosen = {command.name: command for command in available}[args.command]
    _pin_home()
    if chosen.name in LEDGER_NOTICE_COMMANDS:
        _name_ledger(chosen, sys.stderr)
    return execute(chosen, args, sys.stdout, sys.stderr)
