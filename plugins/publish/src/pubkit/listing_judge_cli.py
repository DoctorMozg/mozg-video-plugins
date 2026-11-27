"""The judged half of `listing`: the facts of the film, the sheet for the judge and its gate."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from pubkit.atomic_write import write_text_atomically
from pubkit.cli import EXIT_FAILED, EXIT_OK
from pubkit.listing_corpus import read_film_lines
from pubkit.listing_judge import (
    accepted_json,
    read_answer,
    run_gate,
    sheet_files,
    write_sheet,
)
from pubkit.listing_loader import read_listing
from pubkit.rules import RuleRegistry
from pubkit.text import counted

# `add_parser` of the subparsers of `listing`.
AddParser = Callable[..., argparse.ArgumentParser]


def add_script_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--script",
        metavar="FILE",
        help="a script text, such as a translation, that replaces the one the package names",
    )


def configure_judge(add: AddParser, registry: Callable[[], RuleRegistry]) -> None:
    facts = add(
        "facts",
        help="print what the film holds, one line to an id",
        description="Print the facts a text may rest on: the brief's words, each beat, fact, "
        "narration line, scene and shot behind its id, then the script with numbered lines. "
        "Exit status 0, or 2 when the package or its script cannot be read.",
    )
    facts.add_argument("package", help="the production package, a JSON file")
    add_script_argument(facts)
    facts.set_defaults(handler=_facts)
    sheet = add(
        "sheet",
        help="write the round folder a judge reads",
        description="Write listing.txt (each title, description and caption under its path), "
        "film.txt (the facts of the film) and rules.md (the rules a judge reads, now LST-015) "
        "into a folder, which is made when it is not there. Exit status 0, or 2 when a file "
        "cannot be read or written.",
    )
    sheet.add_argument("listing", help="the upload listing, a JSON file")
    sheet.add_argument("--package", required=True, help="the production package of the film")
    sheet.add_argument("--out", required=True, metavar="DIR", help="the round folder to write")
    add_script_argument(sheet)
    sheet.set_defaults(handler=lambda args, out, err: _sheet(args, out, registry))
    gate = add(
        "gate",
        help="keep the findings of a judge's answer that the listing backs",
        description="Hold the answer of the listing judge to the listing: a finding is kept when "
        "its rule is read in the round, its severity is within the ceiling of the tier, its "
        "path is a title, description or caption and a double-quoted part of its quote stands "
        "in the text there. The kept findings go to --out. Exit status 0 when everything holds, "
        "1 when a finding was withdrawn, a rule is unjudged or the answer is wrong, 2 when the "
        "command could not run.",
    )
    gate.add_argument("listing", help="the upload listing, a JSON file")
    gate.add_argument("answer", help="the judge's answer, a JSON file")
    gate.add_argument(
        "--out", required=True, metavar="FILE", help="the JSON file for kept findings"
    )
    gate.set_defaults(handler=lambda args, out, err: _gate(args, out, registry))


def _script(args: argparse.Namespace) -> Path | None:
    return None if args.script is None else Path(args.script)


def _facts(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    out.write("\n".join(read_film_lines(Path(args.package), _script(args))) + "\n")
    return EXIT_OK


def _sheet(args: argparse.Namespace, out: TextIO, registry: Callable[[], RuleRegistry]) -> int:
    files = sheet_files(
        read_listing(Path(args.listing)),
        read_film_lines(Path(args.package), _script(args)),
        registry().judged(),
    )
    write_sheet(Path(args.out), files)
    for name, text in files.items():
        out.write(f"{name}: {counted(text.count(chr(10)), 'line')} in {Path(args.out) / name}\n")
    return EXIT_OK


def _gate(args: argparse.Namespace, out: TextIO, registry: Callable[[], RuleRegistry]) -> int:
    result = run_gate(
        read_listing(Path(args.listing)), registry().judged(), read_answer(Path(args.answer))
    )
    write_text_atomically(Path(args.out), accepted_json(result))
    out.write(result.text())
    return EXIT_OK if result.passed else EXIT_FAILED
