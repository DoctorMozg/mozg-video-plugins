"""The dvr-backup command line: exports the open project to a new .drp and says where it went."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from dvrkit.backup_gate import describe_age
from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.dialogs import DialogProbe, X11DialogProbe
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.readings import Unread, attempt
from dvrkit.session import ResolveSession, connect_resolve

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

logger = logging.getLogger(__name__)

PROG = "dvr-backup"
DEFAULT_LABEL = "snapshot"


@dataclass(frozen=True)
class BackupSources:
    """Everything the command reads or calls, passed in so that tests need no Resolve."""

    connect: Callable[[], Resolve]
    dialogs: DialogProbe
    config: Callable[[], GuardConfig]

    @classmethod
    def system(cls) -> BackupSources:
        return cls(connect=connect_resolve, dialogs=X11DialogProbe(), config=load_config)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Saves the open project and exports it to a new .drp in the backup folder "
        "of the config file, where the guard looks for a fresh backup. Exit status: 0 backup "
        "written, 1 the backup failed, 2 it could not start.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    parser.add_argument(
        "--label",
        default=DEFAULT_LABEL,
        help=f"a word for the file name, such as before-grade (default {DEFAULT_LABEL})",
    )
    return parser


def execute(args: argparse.Namespace, sources: BackupSources, out: TextIO, err: TextIO) -> int:
    """Backs up the project that is open, writing the result to `out` and a refusal to `err`."""
    try:
        config = sources.config()
        session = _open_session(sources, config.backup_dir)
    # A ValueError covers a broken config file (ConfigError) and a project that cannot be bound.
    except (ResolveError, ValueError) as error:
        return refuse(PROG, err, error)
    try:
        write_backup(session, args.label, config.backup_max_age, out)
    except ValueError as error:
        # A label with nothing usable in it: the command was wrong, and nothing was tried.
        return refuse(PROG, err, error)
    except ResolveError as error:
        # Resolve was asked and no usable backup came out, which is a failure, not a mistake.
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    return 0


def write_backup(session: ResolveSession, label: str, max_age: float, out: TextIO) -> Path:
    """Backs the session's project up, says where it went and how long the guard counts it."""
    path = session.backup(label)
    out.write(f"backup: {path}\n")
    fresh = describe_age(max_age)
    out.write(f"project: {session.project_name} (the guard treats it as fresh for {fresh})\n")
    return path


def _open_session(sources: BackupSources, backup_dir: Path) -> ResolveSession:
    refuse_behind_a_dialog(sources.dialogs)
    resolve = sources.connect()
    project = resolve.GetProjectManager().GetCurrentProject()
    if project is None:
        raise ResolveError("no project is open in Resolve; open the project to back up first")
    name = project.GetName()
    logger.info("backing up project %r into %s", name, backup_dir)
    return ResolveSession(resolve, name, backup_dir=backup_dir)


def refuse_behind_a_dialog(dialogs: DialogProbe) -> None:
    """A ResolveError when a dialog is open; a check that cannot look only warns."""
    looked = attempt("the dialog check", dialogs.is_open)
    if isinstance(looked, Unread):
        # Not being able to look is not the same as no dialog; the wrapper's time limit is the net.
        logger.warning("going on without the dialog check: %s", looked.problem)
    elif looked.value:
        raise ResolveError(
            "a dialog is open in Resolve and would freeze every call: dismiss it, then run again"
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    return execute(args, BackupSources.system(), sys.stdout, sys.stderr)
