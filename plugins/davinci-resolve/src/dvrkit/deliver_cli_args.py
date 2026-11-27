"""The dvr-deliver command line: its options and the checks of how they fit together."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from dvrkit.covers import parse_covers, parse_subject_boxes
from dvrkit.deliver import VERTICAL_1080X1920_30
from dvrkit.deliver_platform_model import DEFAULT_MIN_FREE_GIB
from dvrkit.platform_specs import PLATFORMS

PROG = "dvr-deliver"
PRESET = VERTICAL_1080X1920_30
PROFILES = ("platforms", "simple", "review")
DEFAULT_PROFILE = "platforms"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=f"Encodes a {PRESET.width}x{PRESET.height} {PRESET.fps:g} fps ProRes master "
        "from Resolve to H.264/AAC with a measured sound level and a peak limiter, writes a cover "
        "still and prints a QC report. A master of another size or rate is refused, unless "
        "--profile review delivers it at its own size, rate and colour tags. "
        "Nothing is overwritten. "
        "Exit status: 0 clean, 1 the QC found problems (the files are still written), "
        "2 nothing was delivered. "
        "With --platform the file is made to that platform's own preset (keyframe gap, colour "
        "tags, loudness, bit rates) and judged by the eight checks of the preset; a failed "
        "check is status 1 too, and the file is kept. "
        "With --film the files go to a new name in the delivery/ folder of the film, and the "
        "QC report is kept there as a file beside the .mp4. "
        "The default profile, platforms, needs --film and writes a folder of its own in that "
        "delivery/ folder: one file for each of YouTube Shorts, Instagram Reels and TikTok, "
        "each proved by its platform's checks, and the landscape cut as a plain youtube file "
        "when --horizontal names one.",
    )
    parser.add_argument("master", type=Path, help="ProRes master rendered by Resolve")
    parser.add_argument(
        "out", type=Path, nargs="?", help="H.264/AAC .mp4 to write; must not exist (or --film)"
    )
    parser.add_argument(
        "--film",
        type=Path,
        metavar="DIR",
        help="the folder of the film: deliver to a new name in DIR/delivery/ instead of OUT",
    )
    parser.add_argument(
        "--platform",
        choices=PLATFORMS,
        metavar="ID",
        help=f"deliver for one platform's preset: {', '.join(PLATFORMS)}",
    )
    parser.add_argument(
        "--profile",
        choices=PROFILES,
        help="platforms: a folder with a file for each platform (default); simple: one plain "
        "file of the preset above; review: one file at the master's own size and rate",
    )
    parser.add_argument(
        "--horizontal",
        type=Path,
        metavar="MASTER",
        help="a landscape cut of the same video, delivered as a plain youtube file "
        "(with the platforms profile)",
    )
    parser.add_argument(
        "--cover",
        action="append",
        metavar="FILE",
        help="one file: the cover PNG to write (default: next to the .mp4). With the platforms "
        "profile: the picture to use as a cover, FILE for every platform or PLATFORM=FILE for "
        "one; a platform without one gets a frame of the cut. A picture within 1%% of 9:16 is "
        "trimmed evenly to it, the trim is printed",
    )
    parser.add_argument(
        "--subject-box",
        action="append",
        metavar="[PLATFORM=]X,Y,W,H",
        help="where the subject sits in a cover, in pixels of the cover file from the top left, "
        "as the ledger's files[].cover.subject_box (the platforms profile); a trim of the cover "
        "moves and clips it; Instagram's grid band is checked from it",
    )
    parser.add_argument(
        "--cover-at",
        type=float,
        help=f"seconds into the master (default {PRESET.cover_at:g})",
    )
    parser.add_argument(
        "--min-free-gib",
        type=float,
        help=f"GiB to keep free after the file (with --platform; default {DEFAULT_MIN_FREE_GIB:g})",
    )
    parser.add_argument(
        "--json", action="store_true", help="print the report as one JSON object (with --platform)"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="log every ffmpeg command line"
    )
    return parser


def _check_folder_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.out is not None or args.film is None:
        parser.error(
            "the platforms profile writes a folder of its own: give the film (--film DIR) and "
            "no OUT, or --profile simple for one file"
        )
    if args.json:
        parser.error("--json does not work with the platforms profile")
    try:
        args.covers = parse_covers(args.cover or [])
        args.boxes = parse_subject_boxes(args.subject_box or [])
    except ValueError as error:
        parser.error(str(error))


def _check_file_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.horizontal is not None:
        parser.error("--horizontal belongs to the platforms profile")
    if args.subject_box is not None:
        parser.error("--subject-box belongs to the platforms profile")
    if args.cover is not None and len(args.cover) > 1:
        parser.error("--cover names one file here: it is given more than once")
    args.cover = None if args.cover is None else Path(args.cover[0])
    if args.out is None and args.film is None:
        parser.error("name the file to write (OUT), or the folder of the film (--film DIR)")
    if args.out is not None and args.film is not None:
        parser.error("OUT and --film DIR are two ways to say where to write: give one")
    if args.platform is None:
        for flag, given in (
            ("--json", args.json),
            ("--min-free-gib", args.min_free_gib is not None),
        ):
            if given:
                parser.error(f"{flag} works only together with --platform")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(list(argv))
    if args.platform is not None and args.profile is not None:
        parser.error("--platform has its own preset: leave --profile out")
    if args.platform is None and args.profile is None:
        args.profile = DEFAULT_PROFILE
    if args.profile == "platforms":
        _check_folder_args(parser, args)
    else:
        _check_file_args(parser, args)
    return args
