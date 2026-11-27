"""The `falkit recast` command: a one-request plan that puts a new face into one of our takes."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, PROG, refuse
from falkit.config import UPLOAD_MAX_BYTES
from falkit.estimate import Estimator
from falkit.estimate_core import KnownLengths
from falkit.estimate_render import Priced, stale_notice
from falkit.fetch_process import ProcessRunner
from falkit.ledger_cli_write import Refusal
from falkit.ledger_export_file import write_new
from falkit.media_kinds import PICTURE
from falkit.media_look import look_at, named
from falkit.models import Fact, Models
from falkit.plan_inspect import inspect_plan, status_of
from falkit.plan_model import Plan
from falkit.plan_sources import PlanSources
from falkit.recast_plan import RecastRequest, landing_of, recast_document, recast_input
from falkit.recast_render import (
    NO_SHOT_NOTE,
    PHOTO_NOTE,
    UNTESTED_NOTE,
    UPLOAD_PRICE_NOTE,
    long_shot_note,
    recast_text,
)
from falkit.recast_take import RECAST_ENDPOINT, TakeFinder
from falkit.report_json import to_json
from falkit.text import quoted

LOG = logging.getLogger(__name__)

_RATE_PREFIX = "usd_per_second."


def _path(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the path needs a name")
    return Path(os.path.abspath(text))


def _resolution(asked: str, rates: Mapping[str, Fact]) -> str:
    if asked not in rates:
        raise ValueError(
            f"--resolution {quoted(asked)} has no price; the priced ones are {', '.join(rates)}"
        )
    return asked


def _prompt(text: str | None) -> str | None:
    if text is not None and not text.strip():
        raise ValueError("--prompt must hold text, or be left out")
    return text


def _photo(path: Path, runner: ProcessRunner) -> Path:
    """The photo of the new face; anything that is not a picture fal can take is refused."""
    look = look_at(path, UPLOAD_MAX_BYTES, runner)
    if look.kind is None:
        raise Refusal(look.problem or f"{named(path)} could not be looked at")
    if look.kind != PICTURE:
        raise Refusal(f"{named(path)} is a {look.kind}, and a recast takes a photo")
    return path


def _readable(plan: Plan | None, problems: tuple[str, ...], path: Path) -> Plan:
    if plan is None or problems:
        LOG.warning("plan %s has %d problem(s) that stop it", path, len(problems))
        raise Refusal(f"the plan {path} has problems that stop it; `falkit plan check` lists them")
    return plan


def _notes(request: RecastRequest, shot_max: float) -> tuple[str, ...]:
    take = request.take
    notes = [UNTESTED_NOTE, PHOTO_NOTE, UPLOAD_PRICE_NOTE]
    if take.step.links.shot_id is None:
        notes.append(NO_SHOT_NOTE)
    if take.seconds > shot_max:
        notes.append(long_shot_note(take.seconds, shot_max))
    return tuple(notes)


class RecastCommand:
    name = "recast"
    summary = "write a one-request plan that puts a new face into a take of a plan (H3 Max Recast)"

    def __init__(self, sources: PlanSources | None = None) -> None:
        self._sources = PlanSources() if sources is None else sources

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json with the take")
        parser.add_argument(
            "--take", required=True, metavar="REQUEST", help="the take's request id"
        )
        parser.add_argument(
            "--attempt",
            type=int,
            metavar="N",
            help="the try to recast; the newest verified one when left out",
        )
        parser.add_argument(
            "--photo", required=True, type=_path, metavar="FILE", help="the photo of the new face"
        )
        parser.add_argument(
            "--resolution",
            required=True,
            metavar="RES",
            help="768P or 1080P: the rate is billed per second of output at this size",
        )
        parser.add_argument("--prompt", metavar="TEXT", help="who becomes whom, what to keep")
        parser.add_argument(
            "--out", required=True, type=_path, metavar="NEW", help="the new plan file to write"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            return self._recast(args, out, err)
        except Refusal as error:
            LOG.warning("recast refused: %s", error)
            return refuse(PROG, err, error, EXIT_REFUSED)

    def _recast(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        target: Path = args.out
        prompt = _prompt(args.prompt)
        if target.exists():
            raise Refusal(f"{target} already exists and is never replaced")
        what = inspect_plan(args.plan, self._sources)
        plan = _readable(what.review.plan, what.review.plan_problems, args.plan)
        models = what.estimator.models
        recast = models.model_for(RECAST_ENDPOINT)
        resolution = _resolution(args.resolution, recast.facts_under(_RATE_PREFIX))
        runner = self._sources.runner()
        status = status_of(what, self._sources)
        take = TakeFinder(models, runner).find(status, args.take, args.attempt)
        request = RecastRequest(take, _photo(args.photo, runner), resolution, prompt)
        document = recast_document(plan, request, target.parent)
        priced = self._priced(models, request, target.parent)
        write_new(target, to_json(document))
        LOG.info("wrote the recast of %s to %s", take.step.id, target)
        shot_max = recast.fact("shot_max_seconds").number()
        notes = _notes(request, shot_max)
        out.write(recast_text(request, priced, landing_of(plan, take.step), target, notes))
        err.write(stale_notice([priced]))
        return EXIT_OK

    def _priced(self, models: Models, request: RecastRequest, folder: Path) -> Priced:
        fields = recast_input(request, folder)
        video = str(fields["video_url"])
        known = Estimator(models, self._sources.today, KnownLengths({video: request.take.seconds}))
        return Priced(request.id, known.estimate(RECAST_ENDPOINT, fields))
