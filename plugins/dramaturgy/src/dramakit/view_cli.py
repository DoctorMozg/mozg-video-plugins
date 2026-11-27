"""The `view` command: a part of a package as prose Markdown, to read or to keep beside it."""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dramakit.brief_missing import brief_member
from dramakit.check_cli import read_package_script
from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.export_cli import EXIT_EXISTS
from dramakit.package_loader import read_document, read_package
from dramakit.sources import Sources
from dramakit.subject import Subject
from dramakit.text import one_line
from dramakit.view_audio import audio_view
from dramakit.view_bible import bible_view
from dramakit.view_brief import brief_view
from dramakit.view_file import ForeignFileError, Written, write_view
from dramakit.view_part import ViewPart
from dramakit.view_shots import shots_view
from dramakit.view_story import story_view

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Rendered:
    package_id: str
    text: str


def view_command(data: Sources) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Show a part of a production package as prose Markdown, made from the package alone: "
            "brief (the fields that hold an answer, and the gaps that the assumptions mark), "
            "story (the beat table), bible (characters, locations, props and assets), shots (the "
            "shot list and the speech room of the script) or audio (the sound plan, the voiced "
            "lines with their timing, the cues and the overlays). The text goes to the output; "
            "with --out it is written to a file instead, which is made if it is not there; a file "
            "that an earlier run of this view generated, as its first line shows, is replaced only "
            "with --replace and is left alone when it already holds the same text. "
            "The package is not changed. Exit status 0 when the view is shown or written, 2 when "
            "the command could not run (the package cannot be read, the stage that writes the "
            "part has not run yet and the message names it, or the folder of --out is missing), "
            "3 when --out names a file that this view did not generate, which is never replaced, "
            "or a generated file that differs and --replace was not given."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument(
            "part",
            choices=[part.value for part in ViewPart],
            help="the part of the package to show",
        )
        parser.add_argument(
            "--out", metavar="FILE", help="write the view to FILE instead of printing it"
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help="with --out, replace a file that an earlier run of this view generated",
        )
        parser.set_defaults(handler=_handler(data, parser.prog))

    return Command("view", "show a part of a package as prose Markdown", configure)


def _handler(data: Sources, prog: str) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        part = ViewPart(args.part)
        rendered = _render(Path(args.package), part, data)
        if args.out is None:
            out.write(rendered.text)
            return EXIT_OK
        target = Path(args.out)
        try:
            written = write_view(target, part, rendered.text, replace=args.replace)
        except ForeignFileError as refusal:
            err.write(f"{prog}: {one_line(str(refusal))}\n")
            return EXIT_EXISTS
        out.write(_report(written, target, part, rendered.package_id) + "\n")
        return EXIT_OK

    return handle


def _render(package_file: Path, part: ViewPart, data: Sources) -> _Rendered:
    document = read_document(package_file)
    package = read_package(document, str(package_file), needs=part.needs)
    LOG.info("%s: the %s view of %s", package_file, part, package.package_id)
    match part:
        case ViewPart.BRIEF:
            text = brief_view(package, brief_member(document, str(package_file)))
        case ViewPart.STORY:
            text = story_view(package)
        case ViewPart.BIBLE:
            text = bible_view(package)
        case ViewPart.SHOTS | ViewPart.AUDIO:
            subject = Subject(package, read_package_script(package_file, package), data.catalog())
            text = shots_view(subject) if part is ViewPart.SHOTS else audio_view(subject)
    return _Rendered(package.package_id, text)


def _report(written: Written, target: Path, part: ViewPart, package_id: str) -> str:
    where = one_line(str(target))
    what = f"the {part} view of {one_line(package_id)}"
    if written is Written.UNCHANGED:
        return f"{where} already holds {what}"
    verb = "wrote" if written is Written.CREATED else "replaced"
    return f"{verb} {where}: {what}"
