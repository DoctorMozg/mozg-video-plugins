"""The dvr-manifest command line: checks an assembly manifest, binds one from what exists, or maps
viewer notes on a master to the shots of its conform plan."""

from __future__ import annotations

import argparse
import io
import json
import logging
import stat
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError, read_capped
from dvrkit.errors import ResolveError
from dvrkit.manifest import CheckReport, ManifestChecker, not_json_report
from dvrkit.manifest_bind_cli import add_bind_parser, execute_bind
from dvrkit.manifest_fill import add_fill_parser, execute_fill
from dvrkit.manifest_notes import add_notes_parser, execute_notes
from dvrkit.optional import require_package
from dvrkit.report import clipped

logger = logging.getLogger("dvrkit.manifest_cli")

PROG = "dvr-manifest"
# A manifest lists a few thousand entries at most; a file this big is not one and is not read on.
MAX_MANIFEST_BYTES = MAX_JSON_BYTES
UNKNOWN_ID = "(no manifest id)"
ROOT = "<root>"
# An id comes from the file even when it is not a valid one, so what is shown of it is cut.
ID_LIMIT = 80
_VERBOSE_HELP = "log every step to stderr"
SKIN_PURPOSE = "dvr-manifest skin"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Checks an assembly manifest (check), builds one from the clips and the "
        "ledger that exist (bind), adds a planned fill shot to one (fill), maps viewer notes on a "
        "master to its shots (notes), or compares skin colour across the cuts of a bound "
        "manifest (skin). Exit status: 0 nothing failed, 1 a check failed (with --strict, a "
        "warning too) or a file was not written, 2 the command could not run.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = "check a manifest against its schema and the rules a schema cannot state"
    check = commands.add_parser("check", help=summary, description=summary.capitalize() + ".")
    check.add_argument("manifest", type=Path, help="the manifest JSON file")
    check.add_argument(
        "--files",
        action="store_true",
        help="also look at the files the manifest lists: they exist, can be read and hash as "
        "recorded; relative paths start at media_root, else at the folder of the manifest",
    )
    check.add_argument(
        "--strict", action="store_true", help="a warning fails the run, as a failure does"
    )
    check.add_argument("--json", action="store_true", help="print the result as JSON")
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    check.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )
    add_bind_parser(commands)
    add_fill_parser(commands)
    add_notes_parser(commands)
    _add_skin_parser(commands)
    return parser


def _add_skin_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    summary = "compare the skin colour of each face across the cuts of a bound manifest"
    skin = commands.add_parser(
        "skin",
        help=summary,
        description=summary.capitalize() + ". At each cut inside a scene and each "
        "continuity_from joint, the skin hue angle and chroma of each face in the last half "
        "second of the first shot's window are read in its take and compared with the first "
        "half second of the next; a hue turn over the limit the rows give is reported, and a "
        "skin that goes grey or colours up is reported as a chroma change with its hue not "
        "judged (limits measured on one film, UNTESTED beyond it). Faces are paired left to "
        "right; a side without a face, with another count of faces, or with a face too narrow "
        "to read, cannot tell. Report only. Exit status: 0 the rows were made, 1 --out "
        "was not written, 2 the command could not run. Needs numpy and opencv-contrib-python.",
    )
    skin.add_argument("bound", type=Path, help="the bound manifest JSON file")
    skin.add_argument("--out", type=Path, help="also write the rows as JSON to this new file")
    skin.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def _skin(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    try:
        require_package("numpy", SKIN_PURPOSE)
    except ResolveError as error:
        return refuse(PROG, err, error)
    # Imported here, so that the other commands run without numpy and OpenCV.
    from dvrkit.cut_skin import execute_skin

    return execute_skin(args, out, err, PROG)


def _read_manifest(path: Path) -> bytes:
    try:
        mode = path.stat().st_mode
    except FileNotFoundError as error:
        raise FileNotFoundError(f"manifest not found: {path}") from error
    if not stat.S_ISREG(mode):
        raise FileNotFoundError(f"manifest path is not a file: {path}")
    try:
        return read_capped(path, MAX_MANIFEST_BYTES)
    except FileTooLargeError:
        raise ValueError(f"manifest is larger than {MAX_MANIFEST_BYTES} bytes: {path}") from None
    except OSError as error:
        raise OSError(f"cannot read {path}: {error.strerror or error}") from error


def _check(checker: ManifestChecker, data: bytes, args: argparse.Namespace) -> CheckReport:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        # Bytes that are no UTF-8 are no JSON, which is a fault of the data and not of the call.
        logger.warning("%s is not UTF-8 text: %s", args.manifest, error)
        return not_json_report(f"the file is not UTF-8 text: {error.reason} at byte {error.start}")
    return checker.check_text(text, base=args.manifest.parent, verify_files=args.files)


def _exit_status(report: CheckReport, strict: bool) -> int:
    return EXIT_FAILED if report.failed or (strict and report.warned) else 0


def _shown_id(report: CheckReport) -> str | None:
    return None if report.manifest_id is None else clipped(report.manifest_id, ID_LIMIT)


def _summary(report: CheckReport) -> str:
    if not report.findings:
        return "ok"
    counts = report.counts
    return f"{_shown_id(report) or UNKNOWN_ID}: {counts['fail']} fail, {counts['warn']} warn"


def _as_text(report: CheckReport) -> str:
    lines = [
        f"{finding.level} {finding.path or ROOT} {finding.code}: {finding.message}"
        for finding in report.findings
    ]
    return "\n".join([*lines, _summary(report)]) + "\n"


def _as_json(report: CheckReport, ok: bool) -> str:
    payload = {
        "manifest_id": _shown_id(report),
        "ok": ok,
        "counts": report.counts,
        "findings": [asdict(finding) for finding in report.findings],
    }
    return json.dumps(payload, indent=2) + "\n"


def execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Checks one manifest; `out` gets the findings, `err` the reason when it was not checked."""
    logger.info("checking %s (files=%s, strict=%s)", args.manifest, args.files, args.strict)
    try:
        data = _read_manifest(args.manifest)
        report = _check(ManifestChecker.bundled(), data, args)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    status = _exit_status(report, args.strict)
    counts = report.counts
    logger.info("%d fail, %d warn: exit status %d", counts["fail"], counts["warn"], status)
    out.write(_as_json(report, status == 0) if args.json else _as_text(report))
    return status


def _escape_unencodable(stream: TextIO) -> None:
    # A finding quotes the file, and a character the stream cannot encode must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    if args.command == "bind":
        return execute_bind(args, sys.stdout, sys.stderr, PROG)
    if args.command == "fill":
        return execute_fill(args, sys.stdout, sys.stderr, PROG)
    if args.command == "notes":
        return execute_notes(args, sys.stdout, sys.stderr, PROG)
    if args.command == "skin":
        return _skin(args, sys.stdout, sys.stderr)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
