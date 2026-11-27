"""`falkit plan cover`: propose the request that makes a cover from a frame of a key shot, priced,
and write it into the plan on the user's word. Nothing is sent to fal."""

from __future__ import annotations

import argparse
import copy
import logging
import os
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.cover_art import CoverRequest, CoverSpec, build_cover, free_id, title_problem
from falkit.estimate_core import usd
from falkit.judge_plan_file import bump_contract, read_plan_file, replace_plan_file
from falkit.judge_repoint import requests_of
from falkit.ledger_cli_write import Refusal
from falkit.media_forms import FILE_PREFIX
from falkit.plan_inspect import Inspected, inspect_plan
from falkit.plan_loader import parse_plan
from falkit.plan_model import Plan, Step
from falkit.plan_render import check_text
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# The first series of the generation-plan contract that has `shows.cover`.
COVER_CONTRACT = "0.15.0"


class CoverAction:
    name = "cover"
    summary = "propose the request that makes a cover from a frame of a key shot, or write it"
    description = (
        "Propose one edit request that makes a 9:16 cover: a frame grabbed from the take of "
        "--from at --at seconds, with the plates of the people it shows, the subject inside the "
        "central 3:4 band and room at the top for a title. The title is drawn only with --title, "
        "spelled as given. Priced; nothing is sent to fal. --add writes the request into the "
        "plan file, after which the plan's run makes it on the user's word."
    )

    def __init__(self, sources: PlanSources) -> None:
        self._sources = sources

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to read")
        parser.add_argument(
            "--from",
            dest="master",
            required=True,
            metavar="REQUEST",
            help="the video request of the key shot whose take gives the frame",
        )
        parser.add_argument(
            "--at",
            type=float,
            metavar="SECONDS",
            help="the second of that take to grab, counted from its first frame",
        )
        parser.add_argument(
            "--frame",
            type=Path,
            metavar="FILE",
            help="a frame file that exists already, in place of the frame of the take (no --at)",
        )
        parser.add_argument(
            "--plate",
            action="append",
            type=Path,
            default=[],
            metavar="FILE",
            help="a plate file in place of a plate of the plan; one for each shown person, in "
            "the order of the shot's people",
        )
        parser.add_argument(
            "--title", metavar="TEXT", help="the words to draw on the cover; left out, no text"
        )
        parser.add_argument("--add", action="store_true", help="write the request into the plan")
        parser.add_argument("--json", action="store_true", help="print one JSON document")

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        what = inspect_plan(args.plan, self._sources)
        review = what.review
        if review.plan is None or review.plan_problems:
            LOG.warning("plan %s has problems, so no cover is proposed", args.plan)
            err.write(check_text(what.path, review))
            return EXIT_FAILED
        try:
            made = _propose(what, review.plan, args)
        except Refusal as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        if args.add:
            try:
                _add_to_file(args.plan, made)
            except Refusal as error:
                return refuse(PROG, err, error, EXIT_REFUSED)
            out.write(f"added {made.request['id']}\n")
            return EXIT_OK
        out.write(to_json(_document(made)) if args.json else _text(made, args.plan))
        return EXIT_OK


def _master(plan: Plan, request_id: str) -> Step:
    step = plan.step(request_id)
    if step is None:
        raise Refusal(f"the plan has no request {request_id}")
    if step.kind != "video" or step.insert is not None:
        raise Refusal(f"{request_id} is no take of a shot of the main line, so it gives no frame")
    return step


def _propose(what: Inspected, plan: Plan, args: argparse.Namespace) -> CoverRequest:
    master = _master(plan, args.master)
    if args.frame is None:
        _check_second(master, args.at)
    elif args.at is not None:
        raise Refusal("--at and --frame name the frame twice: give one of them")
    if args.title is not None and (problem := title_problem(args.title)):
        raise Refusal(f"--title {problem}")
    folder = args.plan.resolve().parent
    spec = CoverSpec(
        free_id(plan),
        master,
        args.at,
        args.title,
        None if args.frame is None else _file_token(args.frame, "--frame", folder),
        tuple(_file_token(each, "--plate", folder) for each in args.plate),
    )
    try:
        return build_cover(spec, plan, what.estimator)
    except ValueError as error:
        raise Refusal(str(error)) from error


def _check_second(master: Step, at: float | None) -> None:
    if at is None:
        raise Refusal("give --at (the second to grab) or --frame (a frame file)")
    if not is_number(at) or at < 0:
        raise Refusal(f"--at must be 0 or more seconds, got {at!r}")
    length = master.expect.duration_s
    if length is not None and at >= length:
        raise Refusal(f"--at {at:g} is past the end of {master.id}, which plans {length:g} s")


def _file_token(path: Path, option: str, folder: Path) -> str:
    if not path.is_file():
        raise Refusal(f"{option} {path} is not a file that exists")
    return FILE_PREFIX + os.path.relpath(path.resolve(), folder)


def _add_to_file(path: Path, made: CoverRequest) -> None:
    original = read_plan_file(path)
    edited = copy.deepcopy(original.document)
    requests_of(edited).append(made.request)
    bump_contract(edited, COVER_CONTRACT, "shows.cover")
    problems = parse_plan(edited).problems
    if problems:
        raise Refusal(f"the plan would break its contract ({problems[0]}), so nothing was written")
    replace_plan_file(original, edited)
    LOG.info("plan %s: cover %s written", path, made.request["id"])


def _text(made: CoverRequest, plan: Path) -> str:
    request = made.request
    lines = [f"cover {request['id']}: one edit on {request['endpoint']}, 9:16"]
    if made.price is None:
        lines.append(f"  {made.note}")
    else:
        expected, worst = usd(made.price.expected_usd), usd(made.price.worst_case_usd)
        lines.append(f"  expected {expected}, worst case {worst}")
    for name in made.without_plate:
        lines.append(f"  no picture of the plan shows {name} alone: drawn from the frame only")
    lines.append(
        f"nothing runs: `falkit plan cover {plan} ... --add` writes it into the plan, and the "
        "guard asks again before it is sent"
    )
    return "\n".join(lines) + "\n"


def _document(made: CoverRequest) -> dict[str, object]:
    found: dict[str, object] = {"cover": made.request, "without_plate": list(made.without_plate)}
    if made.price is not None:
        found["expected_usd"] = made.price.expected_usd
        found["worst_case_usd"] = made.price.worst_case_usd
    return found
