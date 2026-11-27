"""The `falkit fetch` command: downloads the files of a finished call, checks and records them."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TextIO

from falkit.clock import Today
from falkit.command import (
    EXIT_FAILED,
    EXIT_OK,
    EXIT_PENDING,
    EXIT_REFUSED,
    EXIT_SETUP,
    PROG,
    refuse,
)
from falkit.errors import FalError
from falkit.expect import Expect, ExpectError
from falkit.fetch import Failed, Fetched, Fetcher, Job, Outcome, Rejected, Target
from falkit.fetch_download import Downloader
from falkit.fetch_files import numbered_stems, require_stem, safe_stem
from falkit.fetch_http import UrllibTransport
from falkit.fetch_journal import FetchJournal, Origin
from falkit.fetch_policy import display_url
from falkit.fetch_process import SubprocessRunner, ToolError
from falkit.fetch_record import FetchRecorder, NotFetchableError, Plan, StillRunningError
from falkit.fetch_render import Report, report_document, report_text
from falkit.fetch_speech import StepSpeechCheck, makes_own_sound
from falkit.fetch_step import StepCall, StepCalls, StepFinder
from falkit.journal_store import Journal, JournalFactory
from falkit.ledger import Ledger, LedgerFactory
from falkit.measure_speech import SpeechTools
from falkit.models import MODEL_KINDS, Models, ModelsFactory, UnpricedError
from falkit.plan_schema import SchemasFactory
from falkit.plan_sources import PlanSources
from falkit.report_json import to_json
from falkit.schemas import PinnedSchemas
from falkit.settle import Settler
from falkit.text import quoted
from falkit.upload_records import UploadRecords, UploadRecordsFactory

LOG = logging.getLogger(__name__)

# What files fetched by hand are called when the person gives no name.
HAND_STEM = "fetched"
# The price-data fact that says a model's clips can run longer than the length asked.
OVERRUN_FACT = "duration_overrun_seconds"

FetcherFactory = Callable[[], Fetcher]


def default_fetcher() -> Fetcher:
    return Fetcher(Downloader(UrllibTransport()), SubprocessRunner())


def _folder(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the folder needs a name")
    return Path(os.path.abspath(text))


@dataclass(frozen=True)
class _Settings:
    """What the command line says about the files, whichever way their links are found."""

    directory: Path
    stem: str | None
    kind: str | None
    expect: Expect
    last_frame: bool
    overrun_s: float = 0.0

    @classmethod
    def read(cls, args: argparse.Namespace, directory: Path) -> _Settings:
        return cls(directory, args.name, args.kind, _expect_of(args), args.last_frame)


def _expect_of(args: argparse.Namespace) -> Expect:
    try:
        return Expect(
            duration_s=args.expect_duration,
            width=args.expect_width,
            height=args.expect_height,
            fps=args.expect_fps,
            has_audio=None if args.expect_audio is None else args.expect_audio == "yes",
        )
    except ExpectError as error:
        raise ValueError(f"the --expect options are wrong: {error}") from error


def _check_options(args: argparse.Namespace) -> None:
    """The options that are wrong whatever the ledger holds, before any source is opened."""
    if args.step is not None and args.plan is None:
        raise ValueError("--step goes with --plan: it names a request of that plan")
    if args.only_call is not None and args.plan is None:
        raise ValueError("--call goes with --plan and --step: it names one call of that request")
    if args.name is not None:
        require_stem(args.name)
    if args.plan is None and args.out is None:
        raise ValueError(
            "--out is needed: it names the folder for the files "
            "(with --plan, a film_folder in the plan and an out in the request name it)"
        )
    if args.outside and (args.plan is None or args.out is None):
        raise ValueError(
            "--outside goes with --plan and --out: it allows an --out that is not the folder "
            "the plan names for the request"
        )


def _directory_of(args: argparse.Namespace, found: StepCall) -> Path:
    """The folder for the files of a request: the one the plan names, or the --out that is allowed
    to differ from it.
    """
    planned = found.folder
    given: Path | None = args.out
    request = quoted(found.step_id)
    if given is None:
        if planned is None:
            raise ValueError(
                f"--out is needed: the plan names no folder for the request {request} "
                "(a film_folder in the plan and an out in the request do)"
            )
        return planned
    if planned is not None and given != planned and not args.outside:
        raise ValueError(
            f"--out {given} is not the folder the plan names for the request {request}, "
            f"{planned}: drop --out to use that one, or add --outside to fetch to {given} anyway"
        )
    if planned is not None and given != planned:
        LOG.warning("request %s is fetched to %s, outside the planned %s", request, given, planned)
    return given


def _kind_of(models: Models, endpoint: str, err: TextIO) -> str | None:
    try:
        return models.model_for(endpoint).kind
    except UnpricedError as error:
        LOG.warning("no kind for %s: %s", endpoint, error)
        err.write(
            f"{PROG}: note: {endpoint} is not in the price data, so its files are not checked "
            "against a kind and the call keeps its worst-case charge\n"
        )
        return None


def _overrun_of(models: Models, endpoint: str) -> float:
    """How much longer than asked this model's clips can run; 0 for one that does not say."""
    try:
        fact = models.model_for(endpoint).optional_fact(OVERRUN_FACT)
    except UnpricedError:
        return 0.0
    if fact is None:
        return 0.0
    seconds = fact.number()
    LOG.info("%s clips can run %g s over the length asked", endpoint, seconds)
    return seconds


def _calls_asked(found: StepCalls, only: str | None) -> tuple[StepCall, ...]:
    """Every call of the request, or the one named by --call."""
    if only is None:
        return found.calls
    asked = tuple(each for each in found.calls if each.tool_use_id == only)
    if not asked:
        ids = ", ".join(each.tool_use_id for each in found.calls)
        raise ValueError(f"--call {quoted(only)} is no call of the request; its calls are {ids}")
    return asked


def _reports_text(reports: list[Report]) -> str:
    if len(reports) == 1:
        return report_text(reports[0])
    return "".join(f"{report.call}:\n{report_text(report)}" for report in reports)


def _reports_json(reports: list[Report]) -> str:
    if len(reports) == 1:
        return to_json(report_document(reports[0]))
    return to_json({"calls": [report_document(report) for report in reports]})


def _status_of(outcomes: tuple[Outcome, ...]) -> int:
    """A refusal outranks an error: it needs a decision, and a retry would not change it."""
    if any(isinstance(o, Rejected) or (isinstance(o, Failed) and o.refused) for o in outcomes):
        return EXIT_REFUSED
    if any(isinstance(o, Failed) or (isinstance(o, Fetched) and o.frame_problem) for o in outcomes):
        return EXIT_FAILED
    return EXIT_OK


def _fetched_count(outcomes: tuple[Outcome, ...]) -> int:
    return sum(isinstance(outcome, Fetched) for outcome in outcomes)


def _distinct(urls: list[str]) -> tuple[str, ...]:
    """Each link once, in the order given; a link repeated with another query is the same file."""
    seen: dict[str, str] = {}
    for url in urls:
        seen.setdefault(display_url(url), url)
    return tuple(seen.values())


def _writer(recorder: FetchRecorder, plan: Plan) -> Callable[[Outcome], None]:
    def write(outcome: Outcome) -> None:
        try:
            recorder.record(plan, outcome)
        except (FalError, OSError) as error:
            if isinstance(outcome, Fetched):
                raise FalError(
                    f"{outcome.path} was kept, but the ledger did not take it: {error}"
                ) from error
            raise

    return write


def _nothing(outcome: Outcome) -> None:
    """Links given by hand have no call, so there is nothing to write down."""


@dataclass(frozen=True)
class FetchSources:
    """What a run reads besides its command line; each is opened only when the run needs it."""

    ledger: LedgerFactory = Ledger.at_default_home
    models: ModelsFactory = Models.load
    schemas: SchemasFactory = PinnedSchemas
    today: Today | None = None
    uploads: UploadRecordsFactory = UploadRecords.at_default_home
    journal: JournalFactory = Journal.at_default_home
    speech: SpeechTools = field(default_factory=SpeechTools)


class FetchCommand:
    name = "fetch"
    summary = "download the files of a finished call, check them with ffprobe, record them"

    def __init__(
        self, sources: FetchSources | None = None, fetcher: FetcherFactory = default_fetcher
    ) -> None:
        # Opened when a run needs them, so a wrong option fails before any of them.
        self._sources = FetchSources() if sources is None else sources
        self._fetcher = fetcher

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        what = parser.add_mutually_exclusive_group(required=True)
        what.add_argument(
            "call",
            nargs="?",
            metavar="CALL",
            help="a finished call of the ledger, by its tool_use_id or its request id",
        )
        what.add_argument(
            "--url",
            action="append",
            metavar="URL",
            help="a link to fetch by hand, repeated for more; nothing is written to the ledger",
        )
        what.add_argument(
            "--plan",
            type=Path,
            metavar="PLAN",
            help="a plan.json: fetch the calls of its request named by --step, and check the "
            "files against that request's own expect (the --expect options are then refused)",
        )
        parser.add_argument(
            "--step",
            metavar="ID",
            help="with --plan: the id of the request whose calls are fetched",
        )
        parser.add_argument(
            "--call",
            dest="only_call",
            metavar="TOOL_USE_ID",
            help="with --plan: fetch only this call of the request; every call of it that has "
            "a result and is not yet verified is fetched when left out",
        )
        parser.add_argument(
            "--out",
            type=_folder,
            metavar="DIR",
            help="the folder for the files; it is made if missing and nothing in it is overwritten "
            "(needed, except with --plan when the plan names the folder of the request: "
            "<plan folder>/<film_folder>/<out>)",
        )
        parser.add_argument(
            "--outside",
            action="store_true",
            help="with --plan and --out: fetch to an --out that is not the folder the plan names "
            "for the request, which is refused otherwise",
        )
        parser.add_argument(
            "--name",
            metavar="STEM",
            help="the file name without its suffix; several files get -1, -2 and so on "
            f"(default: the id of the call, or {HAND_STEM} for links by hand; with --plan, when "
            "the plan names the folder of the request, STEP-tN, where N is the place of the call "
            "among the calls of that request in the ledger, refused and failed ones counted)",
        )
        parser.add_argument(
            "--kind",
            choices=MODEL_KINDS,
            help="what the files must be; for a call it is read from the price data",
        )
        parser.add_argument("--expect-duration", type=float, metavar="SECONDS")
        parser.add_argument("--expect-width", type=int, metavar="PIXELS")
        parser.add_argument("--expect-height", type=int, metavar="PIXELS")
        parser.add_argument("--expect-fps", type=float, metavar="FPS")
        parser.add_argument(
            "--expect-audio",
            choices=("yes", "no"),
            help="the files must have a sound track (yes) or none (no)",
        )
        parser.add_argument(
            "--last-frame",
            action="store_true",
            help="also save the last frame of each video, as NAME.last.png beside it",
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        _check_options(args)
        try:
            if args.url:
                reports = [self._fetch_links(_distinct(args.url), _Settings.read(args, args.out))]
            elif args.plan is not None:
                reports = self._fetch_step(args, err)
            else:
                reports = [self._fetch_call(args.call, _Settings.read(args, args.out), err)]
        except StillRunningError as error:
            return refuse(PROG, err, error, EXIT_PENDING)
        except NotFetchableError as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        except ToolError as error:
            return refuse(PROG, err, error, EXIT_SETUP)
        out.write(_reports_json(reports) if args.json else _reports_text(reports))
        return _status_of(tuple(outcome for report in reports for outcome in report.outcomes))

    def _fetch_step(self, args: argparse.Namespace, err: TextIO) -> list[Report]:
        if args.step is None:
            raise ValueError("--plan needs --step: name the request whose calls are to be fetched")
        if _expect_of(args) != Expect():
            raise ValueError(
                "the --expect options cannot be combined with --plan: "
                "the files are checked against the request's own expect"
            )
        finder = StepFinder(self._sources.ledger, self._sources.schemas, self._sources.uploads)
        found = finder.find(args.plan, args.step)
        calls = _calls_asked(found, args.only_call)
        if len(calls) > 1 and args.name is not None:
            raise ValueError(
                "--name names the files of one call, and the request has "
                f"{len(calls)}: add --call to pick one"
            )
        reports: list[Report] = []
        refused: dict[str, NotFetchableError] = {}
        for call in calls:
            try:
                reports.append(self._fetch_planned(args, call, err))
            except NotFetchableError as error:
                refused[call.tool_use_id] = error
        if not reports:
            # Nothing was fetched: the call that stands for the request says why.
            raise refused[found.standing if args.only_call is None else args.only_call]
        for call_id, why in refused.items():
            err.write(f"{PROG}: not fetched, {call_id}: {why}\n")
        return self._with_speech_check(args, found.endpoint, reports)

    def _with_speech_check(
        self, args: argparse.Namespace, endpoint: str, reports: list[Report]
    ) -> list[Report]:
        """Puts the speech reading of an H3 take on the last report that fetched a file."""
        fresh = [i for i, report in enumerate(reports) if _fetched_count(report.outcomes)]
        if not fresh:
            return reports
        sources = self._sources
        if not makes_own_sound(sources.models(), endpoint):
            return reports
        plan_sources = PlanSources(
            models=sources.models,
            ledger=sources.ledger,
            schemas=sources.schemas,
            today=sources.today,
            uploads=sources.uploads,
            journal=sources.journal,
        )
        text = StepSpeechCheck(plan_sources, sources.speech).text_for(args.plan, args.step)
        if text is not None:
            reports[fresh[-1]] = replace(reports[fresh[-1]], speech=text)
        return reports

    def _fetch_planned(self, args: argparse.Namespace, found: StepCall, err: TextIO) -> Report:
        directory = _directory_of(args, found)
        # A plan that names no folder for the request leaves the naming as it is for any call.
        planned_stem = None if found.folder is None else found.stem_in(directory)
        LOG.info("request %s: files go to %s as %s", found.step_id, directory, planned_stem)
        settings = _Settings.read(args, directory)
        settings = replace(settings, stem=args.name or planned_stem, expect=found.expect)
        origin = Origin(found.plan_id, found.step_id, found.film, found.rank, found.context)
        return self._fetch_call(found.tool_use_id, settings, err, origin)

    def _fetch_call(
        self, call: str, settings: _Settings, err: TextIO, origin: Origin | None = None
    ) -> Report:
        models = self._sources.models()
        journal = FetchJournal(self._sources.journal, origin)
        recorder = FetchRecorder(
            self._sources.ledger(), Settler(models, self._sources.today), journal
        )
        plan = recorder.plan(call)
        kind = settings.kind or _kind_of(models, plan.entry.endpoint, err)
        settings = replace(settings, overrun_s=_overrun_of(models, plan.entry.endpoint))
        stems = numbered_stems(settings.stem or safe_stem(plan.entry.tool_use_id), len(plan.links))
        targets = tuple(Target(wanted.url, stems[wanted.number - 1]) for wanted in plan.wanted)
        LOG.info("fetching %d of %d link(s) of %s", len(targets), len(plan.links), call)
        outcomes = self._fetch(targets, settings, kind, _writer(recorder, plan))
        return Report(
            plan.entry.tool_use_id,
            settings.directory,
            outcomes,
            earlier=len(plan.links) - len(plan.wanted),
            missing=len(plan.wanted) - _fetched_count(outcomes),
            settlement=recorder.finish(plan),
        )

    def _fetch_links(self, links: tuple[str, ...], settings: _Settings) -> Report:
        stems = numbered_stems(settings.stem or HAND_STEM, len(links))
        targets = tuple(Target(url, stem) for url, stem in zip(links, stems, strict=True))
        LOG.info("fetching %d link(s) given by hand", len(links))
        outcomes = self._fetch(targets, settings, settings.kind, _nothing)
        return Report(
            None, settings.directory, outcomes, missing=len(links) - _fetched_count(outcomes)
        )

    def _fetch(
        self,
        targets: tuple[Target, ...],
        settings: _Settings,
        kind: str | None,
        record: Callable[[Outcome], None],
    ) -> tuple[Outcome, ...]:
        if not targets:
            LOG.info("every link already has its file")
            return ()
        job = Job(
            targets,
            settings.directory,
            kind,
            settings.expect,
            settings.last_frame,
            settings.overrun_s,
        )
        done: list[Outcome] = []
        # Each outcome is written down as it arrives, so a stop half-way loses no finished file.
        for outcome in self._fetcher().fetch(job):
            record(outcome)
            done.append(outcome)
        return tuple(done)
