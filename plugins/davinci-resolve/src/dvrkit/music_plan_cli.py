"""The dvr-music-plan command line: writes the request for a sectioned music model."""

from __future__ import annotations

import argparse
import json
import logging
import reprlib
import sys
from collections.abc import Sequence
from dataclasses import MISSING, fields
from pathlib import Path
from typing import TextIO

from dvrkit.cli import configure_logging, refuse
from dvrkit.cli_io import FileTooLargeError, read_capped_text
from dvrkit.music_plan import DEFAULT_OUTPUT_FORMAT, Request, Section, request_for, total_minutes
from dvrkit.strict_json import RepeatedKeyError, loads_strict

logger = logging.getLogger("dvrkit.music_plan_cli")

PROG = "dvr-music-plan"
REQUIRED_KEYS = tuple(field.name for field in fields(Section) if field.default is MISSING)
OPTIONAL_KEYS = tuple(field.name for field in fields(Section) if field.default is not MISSING)
KEYS_TEXT = f"{', '.join(REQUIRED_KEYS)} and optionally {', '.join(OPTIONAL_KEYS)}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Builds the request for a music model that plans by sections, writes it to a "
        "new file and prints the minutes it will bill. "
        "Exit status: 0 written, 2 nothing was written.",
    )
    parser.add_argument(
        "--sections",
        type=Path,
        required=True,
        metavar="FILE",
        help=f"path of a JSON file holding a list of section objects with the keys {KEYS_TEXT}",
    )
    parser.add_argument("--seed", type=int, required=True, help="whole number, 0 or more")
    parser.add_argument("--bpm", type=float, required=True, help="tempo in beats per minute")
    parser.add_argument(
        "--out", type=Path, required=True, help="request JSON to write; must not exist"
    )
    parser.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        help=f"audio format of the music (default {DEFAULT_OUTPUT_FORMAT})",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    return parser


def _section_from(entry: object) -> Section:
    if not isinstance(entry, dict):
        raise ValueError(
            f"must be a JSON object with the keys {KEYS_TEXT}, got {reprlib.repr(entry)}"
        )
    unknown = sorted(set(entry) - {*REQUIRED_KEYS, *OPTIONAL_KEYS})
    if unknown:
        raise ValueError(f"unknown keys {unknown}; the keys are {KEYS_TEXT}")
    missing = [key for key in REQUIRED_KEYS if key not in entry]
    if missing:
        raise ValueError(f"missing keys {missing}; the keys are {KEYS_TEXT}")
    styles = entry["styles"]
    if not isinstance(styles, list):
        raise ValueError(f"styles must be a list of text, got {reprlib.repr(styles)}")
    return Section(**{**entry, "styles": tuple(styles)})


def read_sections(path: Path) -> list[Section]:
    """The sections in a JSON file; every complaint names the file and the index of the section."""
    try:
        # utf-8-sig, because editors on other systems put a byte-order mark in front of JSON.
        text = read_capped_text(path, encoding="utf-8-sig")
    except FileTooLargeError as error:
        raise ValueError(f"{path} is larger than {error.limit} bytes") from None
    except UnicodeDecodeError as error:
        raise ValueError(f"{path} is not UTF-8 text: {error}") from error
    try:
        listed = loads_strict(text)
    except RepeatedKeyError as error:
        # Plain JSON lets the later value win in silence; a hand-edited file repeats keys by slip.
        raise ValueError(f"{path} repeats the key {error.key!r} inside one object") from error
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(listed, list):
        raise ValueError(f"{path} must hold a JSON list of sections, got {reprlib.repr(listed)}")
    if not listed:
        raise ValueError(f"{path} lists no sections")
    sections: list[Section] = []
    for index, entry in enumerate(listed):
        try:
            sections.append(_section_from(entry))
        except ValueError as error:
            raise ValueError(f"{path}: sections[{index}]: {error}") from error
    logger.info("read %d sections from %s", len(sections), path)
    return sections


def write_request(path: Path, request: Request) -> None:
    """Writes the request to a file that must not exist yet; an existing file is never touched."""
    text = json.dumps(request, indent=2) + "\n"
    try:
        # Exclusive create, so a parallel run cannot slip in between a check and the write.
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError as error:
        raise ValueError(
            f"{path} already exists and is never overwritten; name a new file"
        ) from error
    logger.info("wrote the request to %s", path)


def execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Writes the request file and the minutes to bill to `out`, or why it could not to `err`."""
    try:
        sections = read_sections(args.sections)
        request = request_for(sections, args.seed, args.bpm, args.output_format)
        write_request(args.out, request)
    except (ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.write(f"{total_minutes(request['composition_plan']):.5f}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
