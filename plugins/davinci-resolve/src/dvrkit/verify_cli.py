"""The dvr-verify command line: a platform's quality gate and a table of claims, on one file."""

from __future__ import annotations

import argparse
import logging
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import PATH_LIMIT, escape_unencodable, read_bounded_text
from dvrkit.errors import ResolveError
from dvrkit.optional import require_package
from dvrkit.report import clipped, quoted
from dvrkit.strict_json import loads_strict
from dvrkit.verify_claims import ClaimError, Claims, claims_help
from dvrkit.verify_model import LUFS_FLOOR
from dvrkit.verify_run import Asked, Services, verify_file

LOG = logging.getLogger(__name__)

PROG = "dvr-verify"
# A claims file holds a few dozen pairs at most.
MAX_CLAIMS_BYTES = 1024 * 1024
EXAMPLES = """\
examples:
  dvr-verify final.mp4 --platform tiktok
  dvr-verify final.mp4 --platform instagram_reels --expect fps=30 --expect size=1080x1920
  dvr-verify master.mov --platform master --expect size=768x1344 --expect fps=24 --strict
  dvr-verify episode.mov --platform master --loudness-target -16 --look-reference pilot.mov
  dvr-verify episode.mov --platform master --manifest episode.manifest.json
  dvr-verify final.mp4 --platform delivery --claims claims.json --json
"""


def _lufs(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not LUFS_FLOOR < value < 0:
        raise argparse.ArgumentTypeError(
            f"a loudness target is a number of LUFS between {LUFS_FLOOR:g} and 0, got {text!r}"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=(
            "Measures a finished video file and answers two questions: does it pass the eight\n"
            "checks of a platform's preset (container, video, gop, color, audio, decode,\n"
            "loudness, size), and is each statement made about it verified, contradicted or\n"
            "unverified (could not be measured). With --look-reference a ninth check,\n"
            "series_look, compares its look with an episode of its series: a warning at most,\n"
            "the limits UNTESTED; it needs numpy. With --manifest a theme_level check meters the\n"
            "music of the episode where no voice covers it. Exit status: 0 no check failed and\n"
            "no claim is contradicted, 1 one did (with --strict a warning or an unverified claim\n"
            "fails too), "
            "2 the command could not run."
        ),
        epilog=f"{EXAMPLES}\n{claims_help()}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("file", type=Path, metavar="FILE", help="the finished video file")
    parser.add_argument(
        "--platform",
        required=True,
        metavar="ID",
        help="the preset to judge by: a platform id of the platform specs, delivery for the "
        "recipe platform files are made to, or master for a finished master (ProRes or DNx "
        "with PCM sound); an unknown id lists the known ones",
    )
    parser.add_argument(
        "--expect",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="a statement about the file to verify; repeat it for several",
    )
    parser.add_argument(
        "--claims",
        type=Path,
        metavar="CLAIMS.json",
        help="a JSON object of statements, the same KEY: VALUE pairs as --expect",
    )
    parser.add_argument(
        "--loudness-target",
        type=_lufs,
        metavar="LUFS",
        help="judge the integrated loudness against this target instead of the preset's, with "
        "the preset's tolerance or else 1 LU",
    )
    parser.add_argument(
        "--look-reference",
        type=Path,
        metavar="REF",
        help="a finished episode of the same series: the luma histogram and the mean colour of "
        "frames across both files are compared",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        metavar="MANIFEST",
        help="the assembly manifest of the episode: a tenth check, theme_level, meters each music "
        "stem in the file where no voice covers it and warns when it sits more than 2 LU "
        "(UNTESTED) from its own file's level plus the stem's gain_db",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="a warning, a stale preset or an unverified claim fails the run, as a failure does",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    return parser


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    return build_parser().parse_args(list(argv))


def _claims_document(path: Path) -> Mapping[str, object]:
    text = read_bounded_text(path, "claims file", MAX_CLAIMS_BYTES)
    shown = clipped(repr(str(path)), PATH_LIMIT)
    try:
        document = loads_strict(text)
    except ValueError as error:
        raise ClaimError(f"claims file {shown} is not JSON: {clipped(str(error))}") from error
    if not isinstance(document, Mapping):
        raise ClaimError(f"claims file {shown} must hold a JSON object, got {quoted(document)}")
    return document


def _read_claims(args: argparse.Namespace) -> Claims:
    document = None if args.claims is None else _claims_document(args.claims)
    return Claims.read(args.expect, document)


def execute(
    args: argparse.Namespace, out: TextIO, err: TextIO, services: Services | None = None
) -> int:
    """Verifies the file; nothing is written to `out` when the run could not be made."""
    try:
        claims = _read_claims(args)
        if args.look_reference is not None:
            require_package("numpy", f"{PROG} --look-reference")
        asked = Asked(args.loudness_target, args.look_reference, args.manifest)
        verdict = verify_file(args.file, args.platform, claims, services or Services(), asked)
    except ResolveError as error:
        LOG.warning("the run cannot be made: %s", error)
        return refuse(PROG, err, error)
    status = 0 if verdict.passes(args.strict) else EXIT_FAILED
    LOG.info("verdict on %s: exit status %d", args.file, status)
    out.write(verdict.as_json(args.strict) if args.json else verdict.as_text(args.strict))
    return status


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    escape_unencodable(sys.stdout)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
