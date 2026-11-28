"""The `falkit review-page` command: writes the fal section of the film's review page."""

from __future__ import annotations

import argparse
import logging
import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO

from falkit.clock import Clock
from falkit.command import EXIT_FAILED, EXIT_OK, PROG
from falkit.config import LEDGER_NAME, data_home, plugin_version
from falkit.estimate import Estimator
from falkit.estimate_cli import price_plan
from falkit.estimate_render import totals_of
from falkit.media_links import links_for
from falkit.plan_loader import read_plan
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan
from falkit.plan_schema import PlanSchemas
from falkit.plan_sources import PlanSources
from falkit.plan_status import status_as_sent
from falkit.report_json import to_json
from falkit.review_page_io import Gate, ReviewFolder, ReviewPageError, open_page
from falkit.review_page_section import FalSection, FalSectionBuilder, SectionError
from falkit.text import one_line, quoted
from falkit.upload_lengths import PlanFileLengths, UploadedLengths

LOG = logging.getLogger(__name__)

# Opens the page for the person and says whether anything could; a test hands in its own.
Opener = Callable[[Path], bool]


def _folder(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the film folder needs a name")
    return Path(os.path.abspath(text))


def film_of(plan: Plan, given: Path | None) -> Path:
    """The folder of the film whose review page is written: the plan's own, or the one given."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    if given is not None and not given.is_absolute():
        raise ValueError(f"given must be an absolute path, got {quoted(given)}")
    planned = plan.film()
    if planned is not None:
        if given is not None and given != planned:
            raise ValueError(
                f"--film {given} is not the film folder the plan names, {planned}: "
                "drop --film to use that one"
            )
        film = planned
    elif given is not None:
        film = given
    else:
        raise ValueError(
            "the plan names no film_folder, so --film is needed: "
            "it is the folder of the film that holds review/"
        )
    if not film.is_dir():
        raise ValueError(f"the film folder {film} does not exist")
    LOG.info("the review page of plan %s goes to the film %s", plan.plan_id, film)
    return film


def refuse_page_pictures(plan: Plan, folder: ReviewFolder) -> None:
    """A plan that writes into review/ makes the sketches of the page, not takes, so it never
    replaces the takes on it."""
    inside = [
        step.id
        for step in plan.steps
        if (where := plan.folder_of(step)) is not None and where.is_relative_to(folder.root)
    ]
    if inside:
        raise ValueError(
            f"the plan {plan.plan_id} writes {', '.join(inside)} into {folder.root}: those "
            "pictures show on the drama section, which `dramakit review page` writes; give the "
            "plan of the takes"
        )


class ReviewPageCommand:
    name = "review-page"
    summary = "write the fal section of the film's review page: every try at every request"

    def __init__(
        self,
        sources: PlanSources | None = None,
        clock: Clock = time.time,
        opener: Opener = open_page,
    ) -> None:
        # Opened when a run needs them, so a wrong option fails before any of them is read.
        self._sources = PlanSources() if sources is None else sources
        self._clock = clock
        self._opener = opener

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Write the fal section of the review page of a film: each try at each request of the "
            "plan with its state, money, fetched file, last frame and verdict, the take each "
            "request stands on, and what the page cannot work out itself. It reads the plan, the "
            "ledger and the files on disk, calls nothing, replaces review/data/fal.js and "
            "review/index.html in the film folder, and opens the page unless --no-open is given; "
            "the sections of the other plugins stay as they are. --refresh rebuilds the section "
            "without a gate and without a browser: it keeps an open gate on the page, and "
            "--close-gate with it drops that gate once it is answered."
        )
        parser.add_argument(
            "--plan", required=True, type=Path, metavar="PLAN", help="the plan.json to report on"
        )
        parser.add_argument(
            "--film",
            type=_folder,
            metavar="DIR",
            help="the folder of the film; needed only when the plan names no film_folder",
        )
        parser.add_argument(
            "--gate",
            metavar="ID",
            help="the gate the page is opened for, such as fal-plan or a batch; needs --asks",
        )
        parser.add_argument(
            "--asks", metavar="TEXT", help="what the gate asks the person to approve"
        )
        parser.add_argument(
            "--message",
            type=Path,
            metavar="FILE",
            help="the whole gate message, shown on the page so the chat keeps a short summary",
        )
        parser.add_argument(
            "--no-open", action="store_true", help="write the page without opening it"
        )
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="rebuild the section from the plan and the ledger: no gate, no browser",
        )
        parser.add_argument(
            "--close-gate", action="store_true", help="with --refresh, drop the gate that is open"
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of a line"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        gate, carry = _gate_of(args)
        try:
            page, section = self.write_section(args.plan, args.film, gate, carry)
        except SectionError as error:
            return _refuse(error, args.json, out, err)
        except ReviewPageError as error:
            LOG.warning("the review page cannot be written: %s", error)
            err.write(f"{PROG}: {one_line(str(error))}\n")
            return EXIT_FAILED
        opened = None if args.no_open or args.refresh else self._opener(page)
        if opened is False:
            LOG.warning("nothing opened %s", page)
            err.write(f"{PROG}: note: nothing could open the page; open {page} by hand\n")
        out.write(_report(page, section, opened, args.json))
        return EXIT_OK

    def write_section(
        self, plan_file: Path, given: Path | None, gate: Gate | None, carry_gate: bool
    ) -> tuple[Path, FalSection]:
        """Write the fal section and remember what it was built from, for the refresh hook."""
        plan = read_plan(plan_file)
        film = film_of(plan, given)
        folder = ReviewFolder.of_film(film)
        refuse_page_pictures(plan, folder)
        section = self._section(
            plan, plan_file, folder, folder.open_gate("fal") if carry_gate else gate
        )
        page = folder.write("fal", section.document)
        plan_path = Path(os.path.abspath(plan_file))
        args = {"plan": str(plan_path), "film": None if given is None else str(given)}
        folder.remember("fal", args, [plan_path, data_home() / LEDGER_NAME])
        return page, section

    def _section(
        self, plan: Plan, plan_file: Path, folder: ReviewFolder, gate: Gate | None
    ) -> FalSection:
        sources = self._sources
        models = sources.models()
        estimator = Estimator(models, sources.today, UploadedLengths(sources.uploads))
        media = MediaChecker(models, sources.runner())
        estimator = estimator.with_lengths(PlanFileLengths(plan, media, estimator.lengths))
        schemas = PlanSchemas(sources.schemas())
        status = status_as_sent(
            plan, sources.ledger().snapshot(), schemas, links_for(plan, sources.uploads)
        )
        price = totals_of(price_plan(plan, estimator, schemas))
        builder = FalSectionBuilder(
            folder, Path(os.path.abspath(plan_file)), f"{PROG} {plugin_version()}", gate
        )
        return builder.build(status, price, self._clock())


def _gate_of(args: argparse.Namespace) -> tuple[Gate | None, bool]:
    """The gate this run writes and whether it keeps the gate already on the page instead."""
    if args.close_gate and not args.refresh:
        raise ValueError("--close-gate goes with --refresh")
    if args.refresh:
        if args.gate or args.asks or args.message:
            raise ValueError("--refresh writes no gate: drop --gate, --asks and --message")
        return None, not args.close_gate
    return Gate.of(args.gate, args.asks, args.message), False


def rebuild(folder: ReviewFolder, args: Mapping[str, object]) -> None:
    """Rebuild the fal section from a refresh record, keeping the gate on the page."""
    film = args.get("film")
    ReviewPageCommand().write_section(
        Path(str(args["plan"])), None if film is None else Path(str(film)), None, True
    )
    LOG.info("refreshed the fal section of %s", folder.root.parent)


def _refuse(error: SectionError, as_json: bool, out: TextIO, err: TextIO) -> int:
    """The problems are the answer, so text goes to `err` and JSON to `out`, as `plan` does."""
    if as_json:
        out.write(to_json({"written": False, "problems": list(error.problems)}))
    else:
        err.write(f"{PROG}: the fal section cannot be made, {len(error.problems)} problem(s)\n")
        err.writelines(f"  {one_line(problem)}\n" for problem in error.problems)
    return EXIT_FAILED


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _report(page: Path, section: FalSection, opened: bool | None, as_json: bool) -> str:
    if as_json:
        return to_json(
            {
                "written": True,
                "page": str(page),
                "opened": opened,
                "attempts": section.attempts,
                "steps": section.steps,
                "chosen": section.chosen,
                "needs": list(section.needs),
            }
        )
    return (
        f"{one_line(str(page))}: the fal section holds {_count(section.attempts, 'attempt')} "
        f"of {_count(section.steps, 'request')}, {section.chosen} chosen, "
        f"{_count(len(section.needs), 'need')}\n"
    )
