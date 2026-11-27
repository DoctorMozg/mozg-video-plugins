"""The bind command of dvr-manifest: arguments in, a summary and an exit status out."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TextIO

from dvrkit.cli import EXIT_FAILED, refuse
from dvrkit.errors import ResolveError
from dvrkit.manifest_bind import (
    STATUSES,
    Attention,
    Binder,
    BindRequest,
    BindResult,
    BindTools,
    StemAttention,
)
from dvrkit.manifest_bind_folder import Ignored
from dvrkit.manifest_bind_io import ID_RULE, BindRefused, is_valid_id
from dvrkit.manifest_bind_project import DEFAULT_SCENE, FILE_ORIGINS, ProjectOptions
from dvrkit.manifest_checks import Finding
from dvrkit.probe_cli import _positive, _size
from dvrkit.report import clipped

LOG = logging.getLogger("dvrkit.manifest_bind_cli")

TOOL = "dvr-manifest bind"
# A long list would bury the reason that a run stopped, and --json has every entry.
LISTED = 20
LINE_LIMIT = 200
EXAMPLES = """\
examples:
  dvr-manifest bind --folder plates --size 1920x1080 --accept-unjudged "seen" --out assembly.json
  dvr-manifest bind --skeleton plan.json --folder plates --ledger ledger.json --out assembly.json
  dvr-manifest bind --skeleton plan.json --ledger older.json --ledger newer.json --out assembly.json
"""
_VERBOSE_HELP = "log every step to stderr"


def _text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("expected a text that is not empty")
    return value


def _id(value: str) -> str:
    if not is_valid_id(value):
        raise argparse.ArgumentTypeError(f"expected {ID_RULE}, got {clipped(repr(value), 60)}")
    return value


def add_bind_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Adds `bind` to the commands of dvr-manifest."""
    summary = "bind clips, a generation ledger and a skeleton into a manifest of what really exists"
    bind = commands.add_parser(
        "bind",
        help=summary,
        description=summary.capitalize() + ". Every file is probed and hashed, and nothing is "
        "written unless the manifest passes the checker, files included. Exit status: 0 the "
        "manifest was written (shots may still be missing or refused), 1 nothing was written, "
        "2 the command could not run.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    bind.add_argument(
        "--out", type=Path, required=True, metavar="MANIFEST", help="manifest to write"
    )
    bind.add_argument("--skeleton", type=Path, metavar="FILE", help="manifest of planned shots")
    bind.add_argument(
        "--folder", type=Path, metavar="DIR", help="folder of clips, s1.mp4, s1_a2.mp4"
    )
    bind.add_argument(
        "--ledger",
        type=Path,
        action="append",
        metavar="FILE",
        help="generation ledger export; once per export, in any order",
    )
    project = bind.add_argument_group("project", "what a skeleton does not already say")
    project.add_argument("--size", type=_size, metavar="WxH", help="timeline size, 1920x1080")
    project.add_argument("--fps", type=_positive, metavar="N", help="timeline frame rate")
    project.add_argument("--name", type=_text, help="project name")
    project.add_argument(
        "--media-root", type=Path, metavar="DIR", help="folder file paths start at"
    )
    project.add_argument("--language", type=_text, help="spoken language, such as en")
    project.add_argument("--platform", type=_text, help="delivery platform")
    project.add_argument(
        "--origin", choices=FILE_ORIGINS, default="generated", help="origin of shots made of files"
    )
    project.add_argument(
        "--scene-id", type=_id, default=DEFAULT_SCENE, metavar="ID", help="scene of those shots"
    )
    project.add_argument("--no-ai", action="store_true", help="state that nothing is AI generated")
    project.add_argument("--manifest-id", type=_id, metavar="ID", help="id to give, else derived")
    bind.add_argument(
        "--accept-unjudged",
        type=_text,
        metavar="REASON",
        help="without --ledger, bind generated takes nobody judged; the reason is recorded",
    )
    bind.add_argument("--json", action="store_true", help="print the summary as JSON")
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    bind.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def _request(args: argparse.Namespace) -> BindRequest:
    options = ProjectOptions(
        size=args.size,
        fps=args.fps,
        name=args.name,
        media_root=args.media_root,
        language=args.language,
        platform=args.platform,
        origin=args.origin,
        scene_id=args.scene_id,
        no_ai=args.no_ai,
        manifest_id=args.manifest_id,
        accept_unjudged=args.accept_unjudged,
    )
    return BindRequest(args.out, args.skeleton, args.folder, tuple(args.ledger or ()), options)


def _listing(title: str, rows: Sequence[str]) -> list[str]:
    """A titled list that stops after a few rows, because a long one buries the reason."""
    if not rows:
        return []
    rest = [f"  and {len(rows) - LISTED} more"] if len(rows) > LISTED else []
    return [f"{title} ({len(rows)}):", *(f"  {row}" for row in rows[:LISTED]), *rest]


def _attention_rows(attention: Sequence[Attention]) -> list[str]:
    return [
        f"{clipped(item.shot_id, LINE_LIMIT)} {item.status}: {clipped(item.reason, LINE_LIMIT)}"
        for item in attention
    ]


def _stem_attention_rows(attention: Sequence[StemAttention]) -> list[str]:
    return [
        f"stem {clipped(item.stem_id, LINE_LIMIT)} {item.status}: "
        f"{clipped(item.reason, LINE_LIMIT)}"
        for item in attention
    ]


def _ignored_rows(ignored: Sequence[Ignored]) -> list[str]:
    return [
        f"{item.source} {clipped(item.name, LINE_LIMIT)}: {clipped(item.reason, LINE_LIMIT)}"
        for item in ignored
    ]


def _finding_rows(findings: Sequence[Finding]) -> list[str]:
    return [
        f"{item.level} {item.path or '<root>'} {item.code}: {clipped(item.message, LINE_LIMIT)}"
        for item in findings
    ]


def _kinds(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{counts[name]} {name}" for name in STATUSES if counts[name])


def _headline(result: BindResult) -> str:
    if not result.written:
        return f"nothing written: {clipped(str(result.reason), LINE_LIMIT)}"
    line = (
        f"wrote {result.out} ({result.manifest_id}): "
        f"{sum(result.counts.values())} shot(s): {_kinds(result.counts)}"
    )
    stems = sum(result.stem_counts.values())
    return f"{line}; {stems} stem(s): {_kinds(result.stem_counts)}" if stems else line


def _as_text(result: BindResult) -> str:
    attention = [
        *_attention_rows(result.attention),
        *_stem_attention_rows(result.stem_attention),
    ]
    lines = [
        _headline(result),
        *_listing("needs attention", attention),
        *_listing("ignored", _ignored_rows(result.ignored)),
        *_listing("checker findings", _finding_rows(result.findings)),
    ]
    return "\n".join(lines) + "\n"


def _as_json(result: BindResult, status: int) -> str:
    payload = {
        "tool": TOOL,
        "written": result.written,
        "exit_code": status,
        "out": str(result.out),
        "manifest_id": result.manifest_id,
        "reason": result.reason,
        "counts": dict(result.counts),
        "stem_counts": dict(result.stem_counts),
        "attention": [asdict(item) for item in result.attention],
        "stem_attention": [asdict(item) for item in result.stem_attention],
        "ignored": [item.as_dict() for item in result.ignored],
        "findings": [asdict(item) for item in result.findings],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _refused(out: Path, error: BindRefused) -> BindResult:
    """A run that stopped before it had shots to count has only a reason and maybe findings."""
    zeros = dict.fromkeys(STATUSES, 0)
    return BindResult(out, False, None, zeros, (), (), error.findings, str(error))


def execute_bind(
    args: argparse.Namespace, out: TextIO, err: TextIO, prog: str, tools: BindTools | None = None
) -> int:
    """Binds one manifest; `out` gets the summary, `err` the reason when the run could not start."""
    LOG.info("binding to %s", args.out)
    try:
        request = _request(args)
        result = Binder(BindTools.standard() if tools is None else tools).bind(request)
    except BindRefused as error:
        result = _refused(args.out, error)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(prog, err, error)
    status = 0 if result.written else EXIT_FAILED
    LOG.info("%s: exit status %d", "written" if result.written else "not written", status)
    out.write(_as_json(result, status) if args.json else _as_text(result))
    return status
