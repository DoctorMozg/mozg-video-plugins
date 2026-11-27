"""The `listing` command: the targets the delivered cuts call for, and the check of a listing."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from pubkit.cli import EXIT_EXISTS, EXIT_OK, Command, Handler
from pubkit.errors import PubError
from pubkit.listing_check import ListingRun
from pubkit.listing_corpus import read_film
from pubkit.listing_cuts import (
    CutError,
    CutShape,
    calling_cuts,
    cut_of_manifest,
    cut_of_video,
    delivered_videos,
    targets_for,
)
from pubkit.listing_judge_cli import add_script_argument, configure_judge
from pubkit.listing_loader import read_listing
from pubkit.listing_model import Target
from pubkit.listing_subject import Corpus, ListingSubject
from pubkit.rules import RuleRegistry

LOG = logging.getLogger(__name__)

_NO_CALL = "no text (no cut is landscape or longer than a Short)"
_NO_VERTICAL = "no text (no cut is vertical)"


def listing_command(registry: Callable[[], RuleRegistry]) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        targets = actions.add_parser(
            "targets",
            help="say which upload targets the delivered cuts call for",
            description="List the targets that get text: a landscape cut or one longer than a "
            "Short calls for a YouTube video, a vertical cut within that length for a YouTube "
            "Short, and a vertical cut for an Instagram Reel and a TikTok. A target no cut "
            "calls for gets no text. Name the cuts as videos, as bound assembly manifests or as "
            "the film folder, whose delivery folder holds the .mp4 files. Exit status 0, or 2 "
            "when a cut cannot be read.",
        )
        add_cut_arguments(targets)
        targets.add_argument("--json", action="store_true", help="print the answer as JSON")
        targets.set_defaults(handler=_targets)
        checking = actions.add_parser(
            "check",
            help="lint an upload listing against the platform limits and the film",
            description="Run the checks of the listing rules (LST) on a listing file: the limits "
            "of each platform, the hashtags, the chapters, the labels of generated content, "
            "requests to the viewer, machine phrasing, hype, stray Latin in a Russian text, "
            "numbers and names the film does not hold, and sameness with earlier episodes. With "
            "--package the film's words ground the numbers and names; with a cut the targets "
            "and the chapter starts are held to it; with --earlier the listings of earlier "
            "episodes are compared. A check without its data is skipped and says why. Exit "
            "status 1 when a finding is an error, with --strict when it is a warning too, 2 when "
            "the command could not run.",
        )
        checking.add_argument("listing", help="the upload listing, a JSON file")
        checking.add_argument(
            "--package", metavar="FILE", help="the production package of the film"
        )
        checking.add_argument(
            "--earlier",
            action="extend",
            nargs="+",
            default=[],
            metavar="FILE",
            help="the listings of earlier episodes of the series, one or more, oldest first; "
            "name the listing to check before it",
        )
        add_script_argument(checking)
        add_cut_arguments(checking)
        checking.add_argument("--strict", action="store_true", help="exit 1 on a warning too")
        checking.add_argument("--json", action="store_true", help="print the findings as JSON")
        checking.set_defaults(handler=_check_handler(registry))
        viewing = actions.add_parser(
            "view",
            help="show a listing as Markdown to read and to copy from",
            description="Show a listing as Markdown: the text of each target inside a fence, so "
            "that it copies as written, then the sources, the search words and the rejected "
            "candidates. With --out the text is written to a file, which is made if it is not "
            "there and replaced if an earlier run generated it, as its first line shows. Exit "
            "status 0, 2 when the listing cannot be read or the folder of --out is missing, 3 "
            "when --out names a file this view did not generate, which is never replaced.",
        )
        viewing.add_argument("listing", help="the upload listing, a JSON file")
        viewing.add_argument("--out", metavar="FILE", help="write the view to FILE")
        viewing.set_defaults(handler=_view)
        configure_judge(actions.add_parser, registry)

    return Command("listing", "work out and check the upload text of a film", configure)


def add_cut_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--film", metavar="DIR", help="the film folder; its delivery folder holds the .mp4 cuts"
    )
    parser.add_argument(
        "--video",
        action="append",
        default=[],
        metavar="FILE",
        help="a delivered video, measured with ffprobe; repeat it for several",
    )
    parser.add_argument(
        "--cut",
        action="append",
        default=[],
        metavar="MANIFEST",
        help="a bound assembly manifest of a delivered cut; it also gives the start of each scene",
    )


def read_cuts(args: argparse.Namespace, *, required: bool = True) -> tuple[CutShape, ...]:
    """The cuts the arguments name: the film's delivered videos, then --video, then --cut."""
    paths: list[Path] = [] if args.film is None else list(delivered_videos(Path(args.film)))
    cuts = [cut_of_video(path) for path in [*paths, *map(Path, args.video)]]
    cuts += [cut_of_manifest(Path(each)) for each in args.cut]
    if not cuts and required:
        raise CutError("name at least one cut: --film, --video or --cut")
    LOG.info("%d delivered cut(s) read", len(cuts))
    return tuple(cuts)


def _targets(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    cuts = read_cuts(args)
    if args.json:
        found = {
            "targets": [target.value for target in targets_for(cuts)],
            "cuts": [
                {
                    "name": cut.name,
                    "width": cut.width,
                    "height": cut.height,
                    "duration_s": cut.duration_s,
                }
                for cut in cuts
            ],
        }
        out.write(json.dumps(found, indent=2) + "\n")
        return EXIT_OK
    for target in Target:
        calling = calling_cuts(target, cuts)
        if not calling:
            reason = _NO_CALL if target is Target.YOUTUBE_VIDEO else _NO_VERTICAL
            if target is Target.YOUTUBE_SHORT:
                reason = "no text (no cut is vertical and within the length of a Short)"
            out.write(f"{target.value}: {reason}\n")
            continue
        first = calling[0]
        out.write(
            f"{target.value}: text ({first.name}: {first.width}x{first.height}, "
            f"{first.duration_s:.0f} s)\n"
        )
    return EXIT_OK


def _check_handler(registry: Callable[[], RuleRegistry]) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        from pubkit.check_listing import EVALUATORS
        from pubkit.findings_view import exit_status
        from pubkit.listing_check import run_listing_checks

        listing = read_listing(Path(args.listing))
        subject = ListingSubject(
            listing,
            _corpus(args.package, args.script),
            read_cuts(args, required=False),
            tuple(read_listing(Path(each)) for each in args.earlier),
        )
        result = run_listing_checks(registry(), EVALUATORS, subject)
        if args.json:
            out.write(json.dumps(_report(result, listing.listing_id), indent=2) + "\n")
        else:
            out.write(_text(result) + "\n")
        return exit_status(result.findings, args.strict)

    return handle


def _corpus(package_file: str | None, script_file: str | None) -> Corpus:
    if package_file is None:
        if script_file is not None:
            raise PubError("--script needs --package, whose script it replaces")
        return Corpus()
    return read_film(Path(package_file), None if script_file is None else Path(script_file))


def _text(result: ListingRun) -> str:
    from pubkit.findings_view import findings_text

    parts = [f"{len(result.ran)} ran"]
    if result.skipped:
        parts.append(f"{len(result.skipped)} skipped")
    lines = [findings_text(result.findings), "checks: " + ", ".join(parts)]
    lines += [f"skipped {skip.rule} {skip.check}: {skip.reason}" for skip in result.skipped]
    return "\n".join(lines)


def _report(result: ListingRun, listing_id: str) -> dict[str, object]:
    from pubkit.findings_view import summary_json

    return {
        "listing_id": listing_id,
        "findings": [finding.as_dict() for finding in result.findings],
        "summary": summary_json(result.findings),
        "ran": [ref.as_dict() for ref in result.ran],
        "skipped": [skip.as_dict() for skip in result.skipped],
    }


def _view(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from pubkit.listing_view import ForeignFileError, listing_view, write_listing_view

    text = listing_view(read_listing(Path(args.listing)))
    if args.out is None:
        out.write(text)
        return EXIT_OK
    try:
        written = write_listing_view(Path(args.out), text)
    except ForeignFileError as refusal:
        err.write(f"pubkit listing view: {refusal}\n")
        return EXIT_EXISTS
    out.write(f"{written.value} {args.out}\n")
    return EXIT_OK
