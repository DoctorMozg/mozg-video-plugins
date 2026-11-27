"""The dvr-testmedia command line: makes synthetic clips, datasets and contact sheets."""

from __future__ import annotations

import argparse
import io
import json
import logging
import sys
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.errors import ResolveError
from dvrkit.testmedia_dataset import DatasetRecipe, DatasetWriter, WrittenDataset, WrittenFile
from dvrkit.testmedia_kinds import KINDS, ClipPlan, Scale, kind_named, plan_clip
from dvrkit.testmedia_maker import ClipMaker, ClipMismatchError, MadeClip
from dvrkit.testmedia_registry import DATASETS, dataset_named
from dvrkit.testmedia_sheet import MadeSheet, SheetMaker

logger = logging.getLogger("dvrkit.testmedia_cli")

PROG = "dvr-testmedia"
# Enough of a digest to tell two files apart on a line; the JSON output carries all of it.
SHORT_DIGEST = 12
LINE_WIDTH = 100
_VERBOSE_HELP = "log every step to stderr"


class ClipWriter(Protocol):
    def make(self, plan: ClipPlan, target: Path) -> MadeClip: ...


class DatasetBuilder(Protocol):
    def write(self, recipe: DatasetRecipe, folder: Path, scale: Scale) -> WrittenDataset: ...


class SheetDrawer(Protocol):
    def make(self, source: Path, target: Path) -> MadeSheet: ...


@dataclass(frozen=True)
class Workshop:
    """The three makers a command picks from; tests hand in ones that run no program."""

    clips: ClipWriter
    datasets: DatasetBuilder
    sheets: SheetDrawer

    @classmethod
    def standard(cls) -> Workshop:
        return cls(ClipMaker(), DatasetWriter(), SheetMaker())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Makes presentable synthetic media that imitates the defects of real generator "
        "files. Nothing is overwritten: --out must not exist. Exit status: 0 done, 1 a made file "
        "breaks the claims of its kind, 2 the command could not run.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    scales = [scale.value for scale in Scale]
    scale_help = "full is 720x1280 and 4 s, small is 144x256 and 1 s (default: full)"

    def add_command(name: str, summary: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=summary, description=summary.capitalize() + ".")
        command.add_argument("--json", action="store_true", help="print the result as JSON")
        # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
        command.add_argument(
            "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
        )
        return command

    add_command("list", "list the clip kinds and the datasets that can be made")
    clip = add_command("clip", "make one clip of a kind")
    clip.add_argument("kind", help="the clip kind, one of those `list` shows")
    clip.add_argument(
        "--out", type=Path, required=True, help="the MP4 file to write (must not exist)"
    )
    clip.add_argument("--scale", choices=scales, default=Scale.FULL.value, help=scale_help)
    clip.add_argument("--seconds", type=float, help="length in seconds (default: by scale)")
    dataset = add_command("dataset", "make a dataset: clips with the documents around them")
    dataset.add_argument("name", help="the dataset, one of those `list` shows")
    dataset.add_argument("--out", type=Path, required=True, help="the folder to create")
    dataset.add_argument("--scale", choices=scales, default=Scale.FULL.value, help=scale_help)
    sheet = add_command("sheet", "draw a contact sheet: one labelled picture of every clip")
    sheet.add_argument("folder", type=Path, help="the folder whose .mp4 clips are shown")
    sheet.add_argument("--out", type=Path, required=True, help="the PNG file to write")
    return parser


def _json(payload: dict[str, object]) -> str:
    return json.dumps(payload, indent=2) + "\n"


def _listing() -> dict[str, list[dict[str, str]]]:
    kinds = [
        {"name": kind.name, "title": kind.title, "tests": plan_clip(kind).caption} for kind in KINDS
    ]
    datasets = [{"name": recipe.name, "summary": recipe.summary} for recipe in DATASETS]
    return {"kinds": kinds, "datasets": datasets}


def _listing_row(name: str, text: str, width: int) -> str:
    # Breaking only at spaces keeps "8-bit" and "H.264" whole.
    return textwrap.fill(
        text,
        width=LINE_WIDTH,
        initial_indent=f"  {name:<{width}}  ",
        subsequent_indent=" " * (width + 4),
        break_on_hyphens=False,
    )


def _listing_text(listing: dict[str, list[dict[str, str]]]) -> str:
    width = max(len(row["name"]) for rows in listing.values() for row in rows)
    lines = ["clip kinds (dvr-testmedia clip KIND --out FILE):"]
    lines += [_listing_row(row["name"], row["tests"], width) for row in listing["kinds"]]
    lines.append("datasets (dvr-testmedia dataset NAME --out DIR):")
    lines += [_listing_row(row["name"], row["summary"], width) for row in listing["datasets"]]
    return "\n".join(lines) + "\n"


def _clip_result(made: MadeClip, plan: ClipPlan, as_json: bool) -> str:
    if as_json:
        return _json(
            {
                "ok": True,
                "kind": plan.kind.name,
                "scale": plan.scale.value,
                "path": str(made.path),
                "size": made.size,
                "sha256": made.sha256,
                "claims": plan.expected().as_mapping(),
            }
        )
    return (
        f"made {plan.kind.name} ({plan.scale.value}) at {made.path}: "
        f"{made.size} bytes, sha256 {made.sha256[:SHORT_DIGEST]}\n"
    )


def _file_row(file: WrittenFile) -> dict[str, object]:
    return {"name": file.path.name, "size": file.size, "kind": file.kind}


def _dataset_result(written: WrittenDataset, as_json: bool) -> str:
    if as_json:
        return _json(
            {
                "ok": True,
                "dataset": written.name,
                "scale": written.scale.value,
                "folder": str(written.folder),
                "size": written.total_bytes,
                "files": [_file_row(file) for file in written.files],
            }
        )
    head = f"wrote the dataset {written.name} ({written.scale.value}) into {written.folder}:"
    width = max(len(file.path.name) for file in written.files)
    rows = [
        f"  {file.path.name:<{width}}  {file.size:>9} bytes"
        + (f"  {file.kind}" if file.kind else "")
        for file in written.files
    ]
    return "\n".join([head, *rows, f"{written.total_bytes} bytes in all"]) + "\n"


def _sheet_result(made: MadeSheet, as_json: bool) -> str:
    width, height = made.dimensions
    if as_json:
        return _json(
            {
                "ok": True,
                "path": str(made.path),
                "width": width,
                "height": height,
                "tiles": list(made.tiles),
                "size": made.size,
                "sha256": made.sha256,
            }
        )
    shown = "1 clip" if len(made.tiles) == 1 else f"{len(made.tiles)} clips"
    return f"drew {made.path}: {width}x{height}, {shown}, {made.size} bytes\n"


def _make_clip(args: argparse.Namespace, workshop: Workshop) -> str:
    plan = plan_clip(kind_named(args.kind), args.scale, args.seconds)
    made = workshop.clips.make(plan, args.out.absolute())
    return _clip_result(made, plan, args.json)


def _make_dataset(args: argparse.Namespace, workshop: Workshop) -> str:
    recipe = dataset_named(args.name)
    written = workshop.datasets.write(recipe, args.out.absolute(), Scale(args.scale))
    return _dataset_result(written, args.json)


def _draw_sheet(args: argparse.Namespace, workshop: Workshop) -> str:
    made = workshop.sheets.make(args.folder.absolute(), args.out.absolute())
    return _sheet_result(made, args.json)


def _list(args: argparse.Namespace, workshop: Workshop) -> str:
    listing = _listing()
    return _json({"ok": True, **listing}) if args.json else _listing_text(listing)


_COMMANDS: dict[str, Callable[[argparse.Namespace, Workshop], str]] = {
    "list": _list,
    "clip": _make_clip,
    "dataset": _make_dataset,
    "sheet": _draw_sheet,
}


def execute(args: argparse.Namespace, out: TextIO, err: TextIO, workshop: Workshop) -> int:
    """Runs one command; `out` gets the result, `err` the reason when it could not be had."""
    logger.info("running %s", args.command)
    try:
        result = _COMMANDS[args.command](args, workshop)
    except ClipMismatchError as error:
        # A file that breaks its claims is a finding about the data, so it is a result too.
        logger.warning("%s made a file that breaks its claims: %s", args.command, error)
        err.write(f"{PROG}: {error}\n")
        if args.json:
            out.write(_json({"ok": False, "error": str(error)}))
        return EXIT_FAILED
    except (ResolveError, ValueError, OSError) as error:
        logger.warning("%s could not run: %s", args.command, error)
        return refuse(PROG, err, error)
    out.write(result)
    return 0


def _escape_unencodable(stream: TextIO) -> None:
    # A path may hold a character the stream cannot encode, and that must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None, workshop: Workshop | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    return execute(
        args, sys.stdout, sys.stderr, Workshop.standard() if workshop is None else workshop
    )


if __name__ == "__main__":
    sys.exit(main())
