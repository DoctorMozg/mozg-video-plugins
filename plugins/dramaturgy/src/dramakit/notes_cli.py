"""The `notes` command: the owner's words kept in the package, and the things they keep out."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.freshness import Moment, stamp_of
from dramakit.owner_notes import Scope, add_note, lift

LOG = logging.getLogger(__name__)

_KEPT_LAYOUT = "note: the package file is now in the usual layout; json cannot write its old one\n"


def notes_command(now: Moment) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        adding = actions.add_parser(
            "add",
            help="keep the owner's words about a place, scene or shot",
            description="Write the words into the package's owner_notes exactly as said. Each "
            '"no X" in them adds X to the keep_out of the place, scene or shot at once, with '
            "--instead as the sentence that says what is there; without it the entry says the "
            "place is plain and empty. Exit status 0 written, 2 when it could not run.",
        )
        _scope(adding)
        adding.add_argument("words", help="what the owner said, as said")
        adding.add_argument(
            "--instead", help="one sentence that says what is there, without naming the thing"
        )
        adding.set_defaults(handler=_add(now))
        lifting = actions.add_parser(
            "lift",
            help="stop keeping a thing out of a place, scene or shot",
            description="Remove the keep_out entry for a thing; the notes stay as the record. "
            "Exit status 0 removed, 2 when it could not run.",
        )
        _scope(lifting)
        lifting.add_argument("what", help="the thing, as the entry names it")
        lifting.set_defaults(handler=_lift())

    return Command("notes", "keep the owner's words, and what they keep out", configure)


def _scope(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("package", help="the production package, a JSON file")
    chosen = parser.add_mutually_exclusive_group(required=True)
    for scope in Scope:
        chosen.add_argument(f"--{scope.value}", metavar="ID", help=f"the {scope.value} it is about")


def _target(args: argparse.Namespace) -> tuple[Scope, str]:
    return next(
        (scope, getattr(args, scope.value)) for scope in Scope if getattr(args, scope.value)
    )


def _add(now: Moment) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        scope, target = _target(args)
        done = add_note(
            Path(args.package), scope, target, args.words, args.instead, stamp_of(now())
        )
        out.write(f"note {done.note_id} kept for {scope.value} {target}\n")
        for each in done.kept_out:
            out.write(f"keeps out {each.what}; instead: {each.instead}\n")
        if not done.layout_kept:
            err.write(_KEPT_LAYOUT)
        return EXIT_OK

    return handle


def _lift() -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        scope, target = _target(args)
        if not lift(Path(args.package), scope, target, args.what):
            err.write(_KEPT_LAYOUT)
        out.write(f"{args.what} is no longer kept out of {scope.value} {target}\n")
        return EXIT_OK

    return handle
