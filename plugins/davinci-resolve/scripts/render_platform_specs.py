#!/usr/bin/env python3
"""Write the platform specs files of the resolve-deliver skill from the data."""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.platform_specs import DEFAULT_PATH, PlatformPreset, PlatformSpecs, SafeZone
from dvrkit.reference_contents import with_contents
from dvrkit.report import clipped
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.spec_rows import Row

PROG = "render_platform_specs"
LOG = logging.getLogger(PROG)
DEFAULT_OUTPUT_DIR = PLUGIN_ROOT / "skills" / "resolve-deliver" / "references"
MAIN_NAME = "platform-specs.md"
# Every file with a name like this belongs to the script; one that no preset owns is a leftover.
OWNED_GLOB = "platform-*.md"

# A block is the lines of one paragraph, list or table; blocks are separated by a blank line.
Block = list[str]

TITLE = "Platform delivery specs"
GENERATED = (
    "Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. "
    "Edit the data, not this file."
)
INDEX_INTRO = (
    "One file per platform, with its rows and the safe-zone rows that cover it. "
    "This file holds the rest."
)
ZONE_INTRO = "Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it."
ROW_COLUMNS = ("Field", "Value", "Source", "Conf.")
ZONE_COLUMNS = ("Zone", "Margin", "Value", "Source", "Conf.")
GATE_COLUMNS = ("Check", "Rule", "Fields")
SOURCE_COLUMNS = ("Id", "Evidence", "Fetched", "Rows", "URL")
# mdformat pads every table column to at least this many characters.
MIN_COLUMN_WIDTH = 3
REPORT_MARKER = "(evidence: report)"
# Text that mdformat leaves alone wherever it stands; anything else is quoted as code.
_PLAIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 .,:;()/+=%'\"-]|(?<=[A-Za-z0-9])_(?=[A-Za-z0-9]))*")

LEGEND = [
    "- Where sources disagree every row stays, and the strictest reading is the safe one.",
    f"- A source marked {REPORT_MARKER} could not be read again; its value is kept from the "
    "desk research and needs a re-check by hand.",
    "- Conf.: h = platform or standard document, m = one reputable source, "
    "l = third party or convention.",
    "- A gate field with no row is UNVERIFIED for that platform; it is never guessed.",
]


def _platform_file(name: str) -> str:
    return f"platform-{name}.md"


def _code(text: str) -> str:
    if "`" in text:
        raise ValueError(
            f"text with a backtick cannot be quoted as code: {clipped(repr(text), 60)}"
        )
    return f"`{text}`"


def _prose(text: str) -> str:
    # The formatter also collapses a run of spaces, so such text is quoted as code.
    return text if _PLAIN.fullmatch(text) and "  " not in text else _code(text)


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> Block:
    """A pipe table padded the way mdformat pads it, so a formatter run changes nothing."""
    grid = [[_cell(text) for text in row] for row in (header, *rows)]
    widths = [
        max(MIN_COLUMN_WIDTH, *(len(row[column]) for row in grid)) for column in range(len(header))
    ]

    def line(row: Sequence[str]) -> str:
        return "| " + " | ".join(text.ljust(widths[i]) for i, text in enumerate(row)) + " |"

    delimiter = "| " + " | ".join("-" * width for width in widths) + " |"
    return [line(grid[0]), delimiter, *(line(row) for row in grid[1:])]


def _source_cell(row: Row) -> str:
    return row.source_id if row.evidence == "page" else f"{row.source_id} {REPORT_MARKER}"


def _notes(rows: Iterable[Row], key: Callable[[Row], str]) -> list[Block]:
    items = [f"- `{key(row)}`: {_prose(row.note)}" for row in rows if row.note]
    return [["Notes:"], items] if items else []


def _row_cells(row: Row) -> list[str]:
    return [row.field, _code(row.stated), _source_cell(row), row.confidence]


def _head(specs: PlatformSpecs, title: str) -> list[Block]:
    return [
        [f"# {title}"],
        [GENERATED],
        [
            f"- Verified on {specs.verified_on.isoformat()}.",
            f"- Re-verify rows older than {specs.max_age_days} days.",
            *LEGEND,
        ],
    ]


def _index(specs: PlatformSpecs) -> list[Block]:
    return [
        ["## Platform files"],
        [INDEX_INTRO],
        [f"- `{_platform_file(name)}`" for name in specs.platform_names()],
    ]


def _preset(title: str, preset: PlatformPreset, gaps: Sequence[str]) -> list[Block]:
    blocks = [[f"## {title}"], _table(ROW_COLUMNS, (_row_cells(row) for row in preset.rows))]
    if gaps:
        blocks.append([f"UNVERIFIED, no row for these gate fields: {', '.join(gaps)}."])
    return blocks + _notes(preset.rows, lambda row: f"{row.field}[{row.source_id}]")


def _zone_list(zones: Iterable[SafeZone]) -> Block:
    return [f"- `{zone.name}`: {', '.join(zone.applies_to)}" for zone in zones]


def _zone_summary(specs: PlatformSpecs) -> list[Block]:
    zones = list(specs.zones.values())
    covered = {name for zone in zones for name in zone.applies_to}
    uncovered = [name for name in specs.platform_names() if name not in covered]
    universal = specs.universal_safe_zone()
    blocks = [["## Safe zones"], [ZONE_INTRO], _zone_list(zones)]
    if uncovered:
        blocks.append([f"No page states a zone for: {', '.join(uncovered)}."])
    blocks.append(
        [
            "Universal zone, the widest margin on each side over every zone above "
            "(the disclaimer margin is left out): "
            f"top {universal.top}, bottom {universal.bottom}, left {universal.left}, "
            f"right {universal.right} px; confidence {universal.confidence}."
        ]
    )
    return blocks


def _platform_zones(specs: PlatformSpecs, name: str) -> list[Block]:
    zone = specs.safe_zone_for(name)
    if zone is None:
        return [["## Safe zones"], [f"No page states a zone for {name}."]]
    rows = [
        [zone.name, row.field, _code(row.stated), _source_cell(row), row.confidence]
        for row in zone.rows
    ]
    return [
        ["## Safe zones"],
        [ZONE_INTRO],
        _zone_list([zone]),
        _table(ZONE_COLUMNS, rows),
        *_notes(zone.rows, lambda row: row.id.removeprefix("safe_zones.")),
    ]


def _gate(specs: PlatformSpecs) -> list[Block]:
    rows = [
        [rule.id, _prose(rule.rule), ", ".join(rule.fields) or "(no fields)"]
        for rule in specs.qa_gate()
    ]
    return [
        ["## QA gate"],
        [
            "Each check names the fields it compares. A field with no row for a platform is "
            "UNVERIFIED for that platform."
        ],
        _table(GATE_COLUMNS, rows),
    ]


def _sources(specs: PlatformSpecs) -> list[Block]:
    rows = [
        [
            source.source_id,
            source.evidence,
            source.fetched_on.isoformat(),
            str(source.rows),
            f"<{source.url}>",
        ]
        for source in specs.sources()
    ]
    return [
        ["## Sources"],
        ["Fetched is the oldest date among the rows that cite the source."],
        _table(SOURCE_COLUMNS, rows),
    ]


def _main(specs: PlatformSpecs) -> list[Block]:
    return [
        *_head(specs, TITLE),
        *_index(specs),
        *_preset("Master recipe", specs.delivery, ()),
        *_zone_summary(specs),
        *_gate(specs),
        *_sources(specs),
    ]


def _platform(specs: PlatformSpecs, name: str, gate_fields: Sequence[str]) -> list[Block]:
    preset = specs.platform(name)
    return [
        *_head(specs, f"{TITLE}: {name}"),
        [
            "The master recipe, the QA gate and the Sources table, which gives the URL of "
            f"every source id, are in `{MAIN_NAME}`."
        ],
        *_preset("Rows", preset, preset.absent(gate_fields)),
        *_platform_zones(specs, name),
    ]


def _text(blocks: Sequence[Block]) -> str:
    # A file over 100 lines opens with the table of contents the skill lint asks of a reference.
    lines = "\n\n".join("\n".join(block) for block in blocks).splitlines()
    return "\n".join(with_contents(lines)) + "\n"


def _ascii(name: str, text: str) -> str:
    # The table padding counts characters, which is the width of ASCII only.
    stray = next((char for char in text if not char.isascii()), None)
    if stray is not None:
        raise ValueError(f"{name} must be ASCII, found {stray!r}")
    return text


def render(specs: PlatformSpecs) -> dict[str, str]:
    """Every file by name, the main file first; the same data always gives the same text."""
    if not isinstance(specs, PlatformSpecs):
        raise ValueError(f"specs must be a PlatformSpecs, got {clipped(repr(specs), 60)}")
    gate_fields = tuple(dict.fromkeys(name for rule in specs.qa_gate() for name in rule.fields))
    blocks = {MAIN_NAME: _main(specs)}
    for name in specs.platform_names():
        blocks[_platform_file(name)] = _platform(specs, name, gate_fields)
    return {file: _ascii(file, _text(parts)) for file, parts in blocks.items()}


def _read(path: Path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _extras(folder: Path, files: Mapping[str, str]) -> list[Path]:
    """The files in the folder that look generated but that no preset produces."""
    return sorted(path for path in folder.glob(OWNED_GLOB) if path.name not in files)


def _problems(folder: Path, files: Mapping[str, str]) -> list[str]:
    found: list[str] = []
    for name, text in files.items():
        current = _read(folder / name)
        if current is None:
            found.append(f"{folder / name} is missing or unreadable")
        elif current != text:
            found.append(f"{folder / name} is out of date")
    found += [f"{path} is not produced by any platform preset" for path in _extras(folder, files)]
    return found


def _check(folder: Path, files: Mapping[str, str], err: TextIO) -> int:
    problems = _problems(folder, files)
    if not problems:
        LOG.info("the %d files in %s are current", len(files), folder)
        return 0
    for problem in problems:
        err.write(f"{PROG}: {problem}\n")
    err.write(f"{PROG}: run scripts/render_platform_specs.py\n")
    return EXIT_FAILED


def _require_plain(path: Path, verb: str) -> None:
    # A symlink would send the write somewhere the caller did not name.
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"{path} is a symlink or not a regular file, so it is not {verb}")


def _ensure_folder(folder: Path, explicit: bool) -> None:
    if folder.is_dir():
        return
    if folder.exists():
        raise ValueError(f"{folder} exists but is not a folder")
    if not explicit:
        raise ValueError(
            f"the folder {folder} does not exist yet; pass --output to write elsewhere"
        )
    LOG.info("creating %s", folder)
    folder.mkdir(parents=True)


def _replace_all(texts: Mapping[Path, str]) -> None:
    """Writes every text beside its target, then renames them all: a failed write changes none."""
    staged = {path: path.with_name(f".{path.name}.{os.getpid()}.tmp") for path in texts}
    try:
        for path, text in texts.items():
            # Bytes, not text: a platform must not change the line ends behind --check's back.
            staged[path].write_bytes(text.encode("utf-8"))
        for path, temp in staged.items():
            os.replace(temp, path)
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)


def _write(folder: Path, files: Mapping[str, str], explicit: bool, out: TextIO) -> int:
    targets = {folder / name: text for name, text in files.items()}
    extras = _extras(folder, files)
    for path in targets:
        _require_plain(path, "written")
    for path in extras:
        _require_plain(path, "removed")
    stale = {path: text for path, text in targets.items() if _read(path) != text}
    if not stale and not extras:
        LOG.info("the files in %s are current, nothing written", folder)
        out.write(f"up to date: {folder}\n")
        return 0
    _ensure_folder(folder, explicit)
    _replace_all(stale)
    for path, text in stale.items():
        LOG.info("wrote %d characters to %s", len(text), path)
        out.write(f"wrote {path}\n")
    for path in extras:
        path.unlink()
        LOG.info("removed %s", path)
        out.write(f"removed {path}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=f"Writes the platform specs files for the resolve-deliver skill: {MAIN_NAME} "
        "and one platform-ID.md per platform. Exit status: 0 written or current, 1 --check "
        "found a file missing, out of date or left over, 2 it could not run.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    parser.add_argument("--specs", type=Path, default=DEFAULT_PATH, help="the data file to render")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=f"the folder to write the files to (default {DEFAULT_OUTPUT_DIR}); only a folder "
        "given here gets created. A file named platform-*.md that no preset produces is "
        "a leftover: --check reports it and a write removes it",
    )
    parser.add_argument("--check", action="store_true", help="compare only, write nothing")
    return parser


def execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Renders the data and writes or checks the files; refusals go to `err`."""
    folder: Path = DEFAULT_OUTPUT_DIR if args.output is None else args.output
    try:
        specs = PlatformSpecs.load(args.specs)
        LOG.info("read %s: %d rows", args.specs, len(specs.rows()))
        files = render(specs)
        if args.check:
            return _check(folder, files, err)
        return _write(folder, files, args.output is not None, out)
    except (PlatformSpecsError, ValueError, OSError) as error:
        return refuse(PROG, err, error)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
