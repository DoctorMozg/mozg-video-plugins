"""The dvr-init command line: detect what the setup depends on, plan it, apply what is approved."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, TextIO

from dvrkit.cli import configure_logging, refuse
from dvrkit.init_apply import Applier, parse_approval
from dvrkit.init_detect import Detector
from dvrkit.init_plan import SCOPES, Planner
from dvrkit.init_sources import InitSources

PROG = "dvr-init"


class Report(Protocol):
    """What every command produces: text for a person, JSON for a program and an exit status."""

    @property
    def exit_code(self) -> int: ...

    def render(self) -> str: ...

    def as_json(self) -> str: ...


def _folder(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("needs a folder, got an empty string")
    # Claude Code keys a project by the path it was started in, so a link must stay a link.
    path = Path(os.path.abspath(os.path.expanduser(text)))
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{text!r} is not a folder")
    return path


def _approval(text: str) -> tuple[str, str]:
    try:
        return parse_approval(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _approvals(pairs: Sequence[tuple[str, str]]) -> dict[str, str]:
    """The digest approved for each item; one pair given twice counts once."""
    found: dict[str, str] = {}
    for item_id, digest in pairs:
        if found.setdefault(item_id, digest) != digest:
            raise ValueError(f"{item_id!r} is approved with two different digests")
    return found


def _sentence(summary: str) -> str:
    """A command's one-line help as its description; `capitalize()` would lower the acronyms."""
    return summary[:1].upper() + summary[1:] + "."


def _add_common_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--project-dir",
        type=_folder,
        help="the project whose settings are read (default: the current folder)",
    )
    command.add_argument("--json", action="store_true", help="print the result as JSON")


def _add_proposal_options(command: argparse.ArgumentParser) -> None:
    _add_common_options(command)
    command.add_argument(
        "--scope",
        choices=SCOPES,
        default="local",
        help="whose settings get the permission rules: local (this project, kept out of git), "
        "project (this project, shared) or user (every project); default local",
    )
    command.add_argument(
        "--render-root",
        action="append",
        metavar="DIR",
        help="a folder the guard may render into, under a Resolve Media Storage volume; "
        "repeat it for several",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Sets the plugin up. detect and plan only read; apply writes the items you "
        "approved, each after keeping the file it replaces aside. Exit status: 0 nothing "
        "failed, 1 a check failed or an item was blocked, refused or not written, "
        "2 the command could not run.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every read to stderr")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = (
        "run the doctor's checks and list the volumes, the config file and any Resolve MCP "
        "server registered by hand"
    )
    detect = commands.add_parser("detect", help=summary, description=_sentence(summary))
    _add_common_options(detect)
    summary = "show the settings this setup would add, as diffs, each with its approval"
    plan = commands.add_parser("plan", help=summary, description=_sentence(summary))
    _add_proposal_options(plan)
    summary = "write the planned items you approve; the options must be those of the plan"
    apply = commands.add_parser("apply", help=summary, description=_sentence(summary))
    _add_proposal_options(apply)
    apply.add_argument(
        "--approve",
        action="append",
        required=True,
        type=_approval,
        metavar="ITEM=DIGEST",
        help="approve one item with the digest the plan printed for it; repeat it per item",
    )
    return parser


def _report(args: argparse.Namespace, sources: InitSources) -> Report:
    if args.command == "detect":
        return Detector(sources).detect()
    roots = args.render_root or ()
    if args.command == "plan":
        return Planner(sources).plan(args.scope, roots)
    return Applier(sources).apply(args.scope, roots, _approvals(args.approve))


def execute(args: argparse.Namespace, sources: InitSources, out: TextIO, err: TextIO) -> int:
    """Runs one parsed command, writing the result to `out` and a refusal to `err`."""
    try:
        report = _report(args, sources)
    except ValueError as error:
        return refuse(PROG, err, error)
    out.write((report.as_json() if args.json else report.render()) + "\n")
    return report.exit_code


def _project_folder(chosen: Path | None) -> Path:
    if chosen is not None:
        return chosen
    try:
        return Path.cwd()
    except OSError as error:
        raise ValueError(f"cannot tell the current folder ({error}); pass --project-dir") from error


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    try:
        project_dir = _project_folder(args.project_dir)
    except ValueError as error:
        return refuse(PROG, sys.stderr, error)
    return execute(args, InitSources.system(project_dir), sys.stdout, sys.stderr)
