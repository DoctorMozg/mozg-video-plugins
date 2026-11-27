"""The `shots` command: repairs of a shot's own text without opening the package file by hand."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.shot_edit import ShotField, set_shot_field

_KEPT_LAYOUT = "note: the package file is now in the usual layout; json cannot write its old one\n"
_NEXT = (
    "next: seal, check (`dramakit check <package> --stage shots`), render shots.md again and "
    "export again; drama-review judges the new text at the next round\n"
)


def shots_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        setting = actions.add_parser(
            "set",
            help="rewrite the action, start state or end state of one shot",
            description="Replace the text of one field of a shot. A finding of the tail whose "
            "quoted text the edit removed is dropped, with a note. Exit status 0 written, 2 when "
            "it could not run.",
        )
        setting.add_argument("package", help="the production package, a JSON file")
        setting.add_argument("shot_id", help="the id of the shot, such as s07")
        setting.add_argument("field", choices=[field.value for field in ShotField])
        setting.add_argument("text", help="the new text of the field")
        setting.set_defaults(handler=_set())

    return Command("shots", "repair the text of a shot", configure)


def _set() -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        done = set_shot_field(Path(args.package), args.shot_id, ShotField(args.field), args.text)
        out.write(f"{done.shot_id}.{done.field.value}: {done.old!r} -> {done.new!r}\n")
        for note in done.dropped:
            out.write(f"{note}\n")
        out.write(_NEXT)
        if not done.layout_kept:
            err.write(_KEPT_LAYOUT)
        return EXIT_OK

    return handle
