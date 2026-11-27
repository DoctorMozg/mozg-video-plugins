"""The dvr-project command line: opens a listed project, backing up the open one first, or
creates one in place of an empty project, reads the switch back and backs the result up."""

from __future__ import annotations

import argparse
import enum
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, TextIO, TypeVar

from dvrkit.backup_cli import BackupSources, refuse_behind_a_dialog, write_backup
from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig
from dvrkit.project_state import read_state
from dvrkit.session import UNTITLED, ResolveSession
from dvrkit.validate import require_text

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

logger = logging.getLogger(__name__)

PROG = "dvr-project"
VERBOSE_HELP = "log every step to stderr"
T = TypeVar("T")


class Move(enum.Enum):
    STAY = "stay"
    LOAD = "load"
    CREATE = "create"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Opens a project from the project list, backing up the open one first when it "
        "holds work, or creates and saves a new one in place of an empty open project; a project "
        "already open under that name stays. The result is read back and backed up. It never "
        "closes, quits or deletes. "
        "Exit status: 0 the project is open and backed up, 1 a switch or the backup failed "
        "(read the message: the open project may have changed), 2 it could not start (nothing "
        "changed).",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=VERBOSE_HELP)
    actions = parser.add_subparsers(dest="action", required=True, metavar="action")
    for action, text in (
        ("open", "open a project from the project list"),
        ("create", "create and save a new project; a listed one is opened instead"),
    ):
        command = actions.add_parser(action, help=text, description=text.capitalize() + ".")
        command.add_argument("--project", required=True, help="the project to work in")
        # Taken after the action too; SUPPRESS keeps the earlier -v when it is not repeated.
        command.add_argument(
            "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=VERBOSE_HELP
        )
    return parser


def _ask(what: str, call: Callable[[], T]) -> T:
    try:
        return call()
    except Exception as error:
        # A dead handle raises plain TypeError or AttributeError.
        raise ResolveError(
            f"Resolve stopped answering at {what} ({type(error).__name__}: {error})"
        ) from error


def _listed_names(resolve: Resolve) -> list[object]:
    names: object = _ask(
        "the project list",
        lambda: resolve.GetProjectManager().GetProjectListInCurrentFolder(),
    )
    if not isinstance(names, list):
        raise ResolveError(f"Resolve gave {names!r} for the project list, not a list")
    return names


@dataclass(frozen=True)
class Plan:
    """The move, and whether the open project is backed up before it is replaced."""

    move: Move
    backup_open: bool = False


def choose_plan(resolve: Resolve, name: str, action: str) -> Plan:
    """What the switch does; a ResolveError when it could lose work or has nothing to open."""
    state = read_state(resolve)
    if state.name == name:
        logger.info("project %r is already open, so there is no switch", name)
        return Plan(Move.STAY)
    if name in _listed_names(resolve):
        logger.info("project %r is listed, so it is loaded", name)
        move = Move.LOAD
    elif action == "open":
        raise ResolveError(
            f"{name!r} is not in the project list of the current folder; "
            f"`{PROG} create --project {name}` makes it"
        )
    else:
        logger.info("project %r is not listed, so it is created", name)
        move = Move.CREATE
    if state.empty:
        return Plan(move)
    held = "; ".join(state.holds)
    if move is Move.CREATE:
        raise ResolveError(
            f"the open project {state.name!r} is not empty, so a new project does not replace it "
            f"({held}); open another project to leave it, or switch in Resolve yourself"
        )
    if state.never_saved:
        raise ResolveError(
            f"the open {UNTITLED} was never saved and holds work ({held}); saving it opens a "
            f"dialog, so it is not backed up or replaced: save it in Resolve, then open {name!r}"
        )
    logger.info("project %r holds work, so it is backed up before it is replaced", state.name)
    return Plan(move, backup_open=True)


def _read_back(resolve: Resolve, name: str) -> None:
    project = _ask("the read-back", lambda: resolve.GetProjectManager().GetCurrentProject())
    shown = None if project is None else _ask("the read-back", project.GetName)
    if shown != name:
        raise ResolveError(
            f"after the switch the open project is {shown!r}, not {name!r}; nothing was saved "
            "or backed up"
        )


def switch(resolve: Resolve, name: str, move: Move) -> str:
    """Makes the move and reads it back before anything is saved; says what was done."""
    manager = resolve.GetProjectManager()
    if move is Move.STAY:
        return f"none, {name!r} is already open"
    if move is Move.LOAD:
        if _ask("LoadProject", lambda: manager.LoadProject(name)) is None:
            raise ResolveError(f"LoadProject({name!r}) gave None, so the project did not open")
        _read_back(resolve, name)
        return f"loaded {name!r}"
    if _ask("CreateProject", lambda: manager.CreateProject(name)) is None:
        raise ResolveError(
            f"CreateProject({name!r}) gave None, so no project was made; the name may be taken"
        )
    _read_back(resolve, name)
    # Measured: a new project is listed only once it has been saved.
    if _ask("SaveProject", manager.SaveProject) is not True:
        raise ResolveError(f"SaveProject failed for the new project {name!r}")
    if name not in _listed_names(resolve):
        raise ResolveError(f"{name!r} was saved, but the project list does not show it")
    return f"created and saved {name!r}"


def _back_up_open_project(
    resolve: Resolve, sources: BackupSources, config: GuardConfig, out: TextIO
) -> None:
    project = _ask("the open project", lambda: resolve.GetProjectManager().GetCurrentProject())
    if project is None:
        raise ResolveError("no project is open in Resolve, so there is nothing to back up")
    session = ResolveSession(
        resolve,
        _ask("the open project", project.GetName),
        sources.dialogs,
        backup_dir=config.backup_dir,
    )
    write_backup(session, "before-switch", config.backup_max_age, out)


def execute(args: argparse.Namespace, sources: BackupSources, out: TextIO, err: TextIO) -> int:
    """Switches to the named project and backs it up, writing the result to `out`."""
    name = args.project
    try:
        require_text(name, "the project name")
        if name == UNTITLED:
            raise ValueError(f"{UNTITLED!r} is the name Resolve gives a new project; pick another")
        config = sources.config()
        refuse_behind_a_dialog(sources.dialogs)
        resolve = sources.connect()
        plan = choose_plan(resolve, name, args.action)
    # A ValueError covers a bad name and a broken config file (ConfigError).
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    try:
        if plan.backup_open:
            _back_up_open_project(resolve, sources, config, out)
        out.write(f"switch: {switch(resolve, name, plan.move)}\n")
        session = ResolveSession(resolve, name, sources.dialogs, backup_dir=config.backup_dir)
        write_backup(session, f"after-{args.action}", config.backup_max_age, out)
    except ResolveError as error:
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    return execute(args, BackupSources.system(), sys.stdout, sys.stderr)
