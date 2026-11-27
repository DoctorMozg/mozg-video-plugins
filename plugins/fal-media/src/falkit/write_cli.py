"""The `falkit write` command: the brief of a prompt writer, the check of its prompt, the freeze."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.ledger_cli_args import call_id
from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import status_of
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.write_ab import build_ab
from falkit.write_brief import brief_document
from falkit.write_check import check_prompt
from falkit.write_context import WRITTEN_KINDS, load_context, open_plan, writable
from falkit.write_freeze import MAX_ATTEMPTS, freeze_prompt
from falkit.write_stats import ab_report_of, stats_of

LOG = logging.getLogger(__name__)


def _path(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the path needs a name")
    return Path(os.path.abspath(text))


def _ids(text: str) -> tuple[str, ...]:
    found = tuple(part.strip() for part in text.split(",") if part.strip())
    if not found:
        raise argparse.ArgumentTypeError("--steps needs request ids separated by commas")
    return found


def _plan(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("plan", type=_path, metavar="PLAN", help="the plan.json")


def _step(parser: argparse.ArgumentParser) -> None:
    _plan(parser)
    parser.add_argument("--step", required=True, type=call_id, metavar="ID", help="the request")


def _prompt(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--prompt", required=True, type=_path, metavar="FILE", help="the prompt the writer wrote"
    )


def _read_prompt(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise Refusal(f"cannot read the prompt {path}: {error.strerror or error}") from error


class WriteCommand:
    name = "write"
    summary = (
        "the prompt writer agents: the brief of one request, the check of the prompt an agent "
        "wrote, its freeze into the plan with who wrote it, which requests still wait for a "
        "writer, how often written redraws pass, and a plan that pairs code and agent prompts"
    )

    def __init__(self, sources: PlanSources | None = None) -> None:
        self._sources = PlanSources() if sources is None else sources

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="write_command", required=True, metavar="action")
        brief = actions.add_parser(
            "brief",
            help="print everything the writer of one request is given, as JSON",
            description=(
                "The code's draft of the prompt, what a rewrite keeps of it (anchor lines, "
                "reference sentences and their order, named things, sizes), the model's rules, "
                "the earlier tries of the request's chain with their findings and the "
                "registry's corrections, what must stay out of the picture, and the owner's notes."
            ),
        )
        _step(brief)
        brief.add_argument(
            "--notes",
            type=_path,
            metavar="FILE",
            help="the owner's words about the request, kept as written",
        )
        check = actions.add_parser(
            "check",
            help="refuse a written prompt that loses what the draft keeps (exit 3 with reasons)",
        )
        _step(check)
        _prompt(check)
        freeze = actions.add_parser(
            "freeze",
            help="record a checked prompt in the plan with who wrote it",
            description=(
                "A prompt that passes the check replaces the draft and `prompt_source` says an "
                "agent wrote it. A refused try exits 3 with the reasons; the last try, number "
                f"{MAX_ATTEMPTS}, keeps the draft when it is refused, recorded as the code's."
            ),
        )
        _step(freeze)
        _prompt(freeze)
        freeze.add_argument(
            "--attempt",
            type=int,
            default=1,
            choices=range(1, MAX_ATTEMPTS + 1),
            help="the writer's try",
        )
        waiting = actions.add_parser(
            "list", help="list the requests that wait for a writer: pictures and takes with no call"
        )
        _plan(waiting)
        waiting.add_argument("--steps", type=_ids, metavar="ID,ID", help="only these requests")
        waiting.add_argument("--json", action="store_true", help="print JSON")
        stats = actions.add_parser(
            "stats", help="how often the first redraw of a chain passes, by who wrote its prompt"
        )
        _plan(stats)
        stats.add_argument("--json", action="store_true", help="print JSON")
        report = actions.add_parser(
            "ab-report",
            help="pass rates of the takes of a paired plan, by who wrote the prompt and by shot",
        )
        _plan(report)
        report.add_argument("--json", action="store_true", help="print JSON")
        ab = actions.add_parser(
            "ab",
            help="write a plan that draws the same takes from the code's prompt and the writer's",
            description=(
                "For each take named, the plan gets `<id>-agent` after it: the same request and "
                "seed with the prompt from PROMPTS/<id>.txt, held to the check. Where the seed "
                "marks the take (H3, H3 Max) no two takes can share one, so the take becomes "
                "`<id>-code-1`, `<id>-code-2`, `<id>-agent-1` and `<id>-agent-2`, each drawn "
                "on its own marker seed, and carries no joints."
            ),
        )
        _plan(ab)
        ab.add_argument(
            "--steps", required=True, type=_ids, metavar="ID,ID", help="the takes to pair"
        )
        ab.add_argument(
            "--prompts", required=True, type=_path, metavar="DIR", help="the writer's prompts"
        )
        ab.add_argument(
            "--out", required=True, type=_path, metavar="FILE", help="the new plan, beside the plan"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            return self._run(args, out)
        except Refusal as error:
            LOG.warning("write %s refused: %s", args.write_command, error)
            return refuse(PROG, err, error, EXIT_REFUSED)

    def _run(self, args: argparse.Namespace, out: TextIO) -> int:
        action = args.write_command
        if action == "list":
            return self._list(args, out)
        if action == "stats":
            inspected, _ = open_plan(self._sources, args.plan)
            found = stats_of(status_of(inspected, self._sources))
            out.write(to_json(found.as_document()) if args.json else found.text())
            return EXIT_OK
        if action == "ab-report":
            inspected, _ = open_plan(self._sources, args.plan)
            found_ab = ab_report_of(status_of(inspected, self._sources))
            out.write(to_json(found_ab.as_document()) if args.json else found_ab.text())
            return EXIT_OK
        if action == "ab":
            _, pairs = build_ab(self._sources, args.plan, args.prompts, args.steps, args.out)
            for pair in pairs:
                code, agent = ", ".join(pair.code), ", ".join(pair.agent)
                seed = "seeds by marker" if pair.seed is None else f"seed {pair.seed}"
                out.write(f"{pair.shot}: {code} / {agent}: {seed}\n")
            out.write(f"paired plan: {args.out}\n")
            return EXIT_OK
        context = load_context(self._sources, args.plan, args.step)
        if action == "brief":
            notes = None if args.notes is None else _read_prompt(args.notes)
            out.write(to_json(brief_document(context, notes)))
            return EXIT_OK
        prompt = _read_prompt(args.prompt)
        if action == "check":
            reasons = check_prompt(context.step, context.draft, prompt, context.profile)
            if reasons:
                raise Refusal(f"the prompt of {context.step.id} is refused: " + "; ".join(reasons))
            out.write(f"{context.step.id}: the prompt passes\n")
            return EXIT_OK
        frozen = freeze_prompt(context, self._sources, prompt, args.attempt)
        out.write(frozen.text(context.step.id))
        for note in frozen.notes:
            out.write(f"note: {note}\n")
        return EXIT_OK

    def _list(self, args: argparse.Namespace, out: TextIO) -> int:
        inspected, plan = open_plan(self._sources, args.plan)
        status = status_of(inspected, self._sources)
        wanted = None if args.steps is None else set(args.steps)
        rows: list[dict[str, object]] = []
        for step in plan.steps:
            item = status.status_of(step.id)
            if (
                step.kind not in WRITTEN_KINDS
                or (wanted is not None and step.id not in wanted)
                or step.prompt_source is not None
                or (item is not None and item.entries)
            ):
                continue
            try:
                profile = writable(plan, step)
            except Refusal:
                continue
            rows.append({"step": step.id, "kind": step.kind, "writer": profile.writer})
        if args.json:
            out.write(to_json({"waiting": rows}))
        else:
            out.write(
                "".join(f"{row['step']}: {row['writer']}\n" for row in rows)
                or "no request waits for a writer\n"
            )
        return EXIT_OK
