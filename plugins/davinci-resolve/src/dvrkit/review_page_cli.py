"""The dvr-review-page command line: writes the Resolve section of the review page of a film."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import escape_unencodable, json_text, shown_path
from dvrkit.errors import ResolveError
from dvrkit.film_folder import agreed_film_folder
from dvrkit.plugin_info import writer_name
from dvrkit.report import one_line, quoted
from dvrkit.review_page_build import Section, SectionBuilder, SectionSources
from dvrkit.review_page_io import Gate, ReviewFolder, ReviewPageError, open_page
from dvrkit.review_page_validate import check_section

LOG = logging.getLogger(__name__)

PROG = "dvr-review-page"
SECTION = "resolve"
_VERBOSE_HELP = "log every step to stderr"


@dataclass(frozen=True)
class Effects:
    """What the command reaches outside itself: the clock, the browser and its own name."""

    clock: Callable[[], float]
    opener: Callable[[Path], bool]
    writer: str | None

    def __post_init__(self) -> None:
        if not callable(self.clock) or not callable(self.opener):
            raise ValueError("clock and opener must be functions")

    @classmethod
    def system(cls) -> Effects:
        return cls(time.time, open_page, writer_name())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Writes the Resolve section of the review page of a film: the timeline, from "
        "the conform plan when there is one, else from the manifest alone, and the render with "
        "its QC table. Exit status: 0 written, 1 the data could not be made or written, 2 the "
        "command could not run. --refresh rebuilds the section without a gate and without a "
        "browser, and keeps an open gate on the page; --close-gate with it drops that gate.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    parser.add_argument("--manifest", type=Path, required=True, help="the assembly manifest JSON")
    parser.add_argument(
        "--conform-plan",
        type=Path,
        help="the plan that dvr-conform plan wrote; the timeline is read from it, not from the "
        "manifest alone",
    )
    parser.add_argument("--render", type=Path, help="the rendered MP4; needs --qc")
    parser.add_argument(
        "--qc",
        type=Path,
        help="the JSON QC report of that render: what dvr-deliver --platform ID --json or "
        "dvr-verify --json writes (with --film, the _qc.json beside the MP4), the "
        "<master>.render.json of dvr-render run, which also stands for its review copy, or "
        "dvr-render review --json; needs --render",
    )
    parser.add_argument(
        "--film",
        type=Path,
        help="the film folder, when the manifest names none; the same folder when it names one",
    )
    parser.add_argument(
        "--gate",
        metavar="ID",
        help="the gate the page is written for, such as conform or render; needs --asks",
    )
    parser.add_argument(
        "--asks", metavar="TEXT", help="what the gate asks the person to approve; needs --gate"
    )
    parser.add_argument(
        "--message",
        type=Path,
        metavar="FILE",
        help="the whole gate message, shown on the page so the chat keeps a short summary",
    )
    parser.add_argument(
        "--no-open", action="store_true", help="write the page and leave the browser alone"
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="rebuild the section from the files on disk: no gate, no browser",
    )
    parser.add_argument(
        "--close-gate", action="store_true", help="with --refresh, drop the gate that is open"
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def _sources(args: argparse.Namespace) -> SectionSources:
    if (args.render is None) != (args.qc is None):
        given, missing = ("--render", "--qc") if args.qc is None else ("--qc", "--render")
        raise ValueError(f"{given} needs {missing}: give both or neither")
    return SectionSources(args.manifest, args.conform_plan, args.render, args.qc)


def _plural(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _summary(section: Section) -> str:
    counts = section.counts
    parts = [
        _plural(counts["tracks"], "track"),
        _plural(counts["clips"], "clip"),
        _plural(counts["gaps"], "gap"),
        _plural(counts["qc_rows"], "QC row"),
        _plural(counts["needs"], "need"),
    ]
    return ", ".join(parts)


def _not_written(
    args: argparse.Namespace, out: TextIO, err: TextIO, headline: str, problems: Sequence[str] = ()
) -> int:
    LOG.warning("%s", headline)
    err.write(f"{PROG}: {headline}\n")
    err.writelines(f"  {problem}\n" for problem in problems)
    if args.json:
        out.write(json_text({"written": False, "problems": list(problems) or [headline]}))
    return EXIT_FAILED


def _done(args: argparse.Namespace, page: Path, section: Section) -> str:
    if args.json:
        return json_text(
            {
                "written": True,
                "page": str(page),
                "gate": section.document.get("gate"),
                "counts": section.counts,
                "needs": section.document.get("needs", []),
            }
        )
    return f"{shown_path(page)} written: {_summary(section)}\n"


class SectionRefused(Exception):
    """The section does not fit the contract, so nothing was written."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("the page data does not fit the contract, so nothing was written:")
        self.problems = tuple(problems)


def write_section(
    sources: SectionSources,
    given: Path | None,
    gate: Gate | None,
    carry_gate: bool,
    effects: Effects,
) -> tuple[Path, Section]:
    """Write the resolve section and remember what it was built from, for the refresh hook."""
    folder = ReviewFolder.of_film(agreed_film_folder(sources.manifest, given))
    builder = SectionBuilder(folder, effects.clock, effects.writer)
    section = builder.build(sources, folder.open_gate(SECTION) if carry_gate else gate)
    check = check_section(section.document)
    if check.problems:
        raise SectionRefused(check.problems)
    page = folder.write(SECTION, section.document)
    named = [sources.manifest, sources.plan, sources.render, sources.qc]
    files = [Path(os.path.abspath(each)) for each in named if each is not None]
    args = {
        "manifest": str(files[0]),
        "conform_plan": None if sources.plan is None else str(Path(os.path.abspath(sources.plan))),
        "render": None if sources.render is None else str(Path(os.path.abspath(sources.render))),
        "qc": None if sources.qc is None else str(Path(os.path.abspath(sources.qc))),
        "film": None if given is None else str(given),
    }
    folder.remember(SECTION, args, files)
    return page, section


def rebuild(folder: ReviewFolder, args: Mapping[str, object]) -> None:
    """Rebuild the resolve section from a refresh record, keeping the gate on the page."""

    def path(key: str) -> Path | None:
        value = args.get(key)
        return None if value is None else Path(str(value))

    manifest = path("manifest")
    if manifest is None:
        raise ValueError("the refresh record names no manifest")
    sources = SectionSources(manifest, path("conform_plan"), path("render"), path("qc"))
    write_section(sources, path("film"), None, True, Effects.system())
    LOG.info("refreshed the resolve section of %s", folder.root.parent)


def _gate_of(args: argparse.Namespace) -> tuple[Gate | None, bool]:
    """The gate this run writes and whether it keeps the gate already on the page instead."""
    if args.close_gate and not args.refresh:
        raise ValueError("--close-gate goes with --refresh")
    if args.refresh:
        if args.gate or args.asks or args.message:
            raise ValueError("--refresh writes no gate: drop --gate, --asks and --message")
        return None, not args.close_gate
    return Gate.of(args.gate, args.asks, args.message), False


def _write(args: argparse.Namespace, effects: Effects, out: TextIO, err: TextIO) -> int:
    gate, carry = _gate_of(args)
    sources = _sources(args)
    try:
        page, section = write_section(sources, args.film, gate, carry, effects)
    except SectionRefused as refused:
        return _not_written(args, out, err, str(refused), refused.problems)
    except ReviewPageError as error:
        return _not_written(args, out, err, one_line(str(error)))
    out.write(_done(args, page, section))
    if not (args.no_open or args.refresh) and not effects.opener(page):
        err.write(f"{PROG}: the page could not be opened; open {shown_path(page)} in a browser\n")
    return 0


def execute(args: argparse.Namespace, effects: Effects, out: TextIO, err: TextIO) -> int:
    """Runs the command; `out` gets the result, `err` the reasons and the notices."""
    if not isinstance(effects, Effects):
        raise ValueError(f"effects must be Effects, got {quoted(effects)}")
    LOG.info("%s for %s", PROG, shown_path(args.manifest))
    try:
        return _write(args, effects, out, err)
    # A ValueError covers a bad option; an OSError a file that cannot be read.
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    escape_unencodable(sys.stdout)
    escape_unencodable(sys.stderr)
    return execute(args, Effects.system(), sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
