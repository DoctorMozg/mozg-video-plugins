"""The `fountain` command: checks a Fountain script against the rules or writes it in a layout."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.checks import check_script
from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.errors import DramaError
from dramakit.findings_view import exit_status, findings_text, summary_json
from dramakit.fountain import Script
from dramakit.fountain_parser import parse
from dramakit.fountain_writer import write
from dramakit.rules import Mode
from dramakit.rules_loader import RegistrySource
from dramakit.text import counted
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

# A script of five minutes is a few kilobytes; a megabyte leaves room for a feature-length draft.
MAX_SCRIPT_BYTES = 1_000_000
_WHAT = "script file"


def fountain_command(load: RegistrySource) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        linting = actions.add_parser(
            "lint",
            help="check a script against the rules that have a check",
            description="List what the checks find in a script, line by line. "
            "Exit status 1 when a finding is an error, with --strict when it is a warning too.",
        )
        linting.add_argument("file", help="the Fountain script, as UTF-8 text")
        linting.add_argument(
            "--mode",
            choices=[mode.value for mode in Mode],
            help="skip the rules that hold only for other brief modes",
        )
        linting.add_argument("--strict", action="store_true", help="exit 1 on a warning too")
        linting.add_argument("--json", action="store_true", help="print the findings as JSON")
        linting.set_defaults(handler=_lint_handler(load))
        formatting = actions.add_parser(
            "format",
            help="print a script in one fixed layout",
            description="Print the script in the plainest layout that reads back as the same "
            "script. The file is not changed, and notes and boneyards are left out.",
        )
        formatting.add_argument("file", help="the Fountain script, as UTF-8 text")
        formatting.set_defaults(handler=_format)

    return Command("fountain", "check a Fountain script or print it in one layout", configure)


def read_script(name: str) -> Script:
    """The script in the file `name`, whose findings are placed by the name of the file."""
    path = Path(name)
    return script_of(read_script_bytes(path), path)


def read_script_bytes(path: Path) -> bytes:
    """The bytes of a script file; one larger than the cap is refused."""
    return read_capped(path, _WHAT, MAX_SCRIPT_BYTES, DramaError)


def script_of(data: bytes, path: Path) -> Script:
    """The script in bytes read from the file `path`, whose findings are placed by its name."""
    script = parse(decode_utf8(data, _WHAT, path, DramaError), path.name)
    LOG.info("read %s: %d bytes, %d words", path, len(data), script.words)
    return script


def _lint_handler(load: RegistrySource) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        script = read_script(args.file)
        mode = None if args.mode is None else Mode(args.mode)
        findings = check_script(load(), script, mode)
        if args.json:
            report = {
                "source": script.source,
                "words": script.words,
                "findings": [finding.as_dict() for finding in findings],
                "summary": summary_json(findings),
            }
            out.write(json.dumps(report, indent=2) + "\n")
        else:
            out.write(findings_text(findings) + "\n")
        return exit_status(findings, args.strict)

    return handle


def _format(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    script = read_script(args.file)
    if script.problems:
        # The reader may have dropped text it could not place, and a layout would hide that.
        raise DramaError(
            f"{script.source} does not read as Fountain ({counted(len(script.problems), 'problem')}"
            f"), so it is not written again; `fountain lint` lists them"
        )
    out.write(write(script))
    left_out = [
        counted(len(found), noun)
        for found, noun in ((script.notes, "note"), (script.boneyards, "boneyard"))
        if found
    ]
    if left_out:
        err.write(
            f"note: left out {' and '.join(left_out)}, which a written script does not carry\n"
        )
    return EXIT_OK
