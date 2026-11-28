"""Reading a plan file and checking it once: where the plan commands and `media prepare` start."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path

from falkit.estimate import Estimator
from falkit.media_links import links_for
from falkit.models import Models
from falkit.plan_checks import PlanChecker, Review
from falkit.plan_hold import journal_qc, mark_held
from falkit.plan_loader import ParsedPlan, load_plan, parse_plan
from falkit.plan_media import MediaChecker
from falkit.plan_ref_audio import ShortRefAudio
from falkit.plan_schema import PlanSchemas
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus, status_as_sent
from falkit.qc_record import journal_rows
from falkit.strict_json import StrictJsonError
from falkit.text import quoted
from falkit.upload_lengths import PlanFileLengths, UploadedLengths

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Inspected:
    """A plan file after it was read and checked, with what the checks used."""

    path: str
    review: Review
    estimator: Estimator
    schemas: PlanSchemas
    models: Models


def _parse(path: Path) -> ParsedPlan:
    """A file with no strict JSON is a fault of the plan; a missing file is a usage error."""
    try:
        return load_plan(path)
    except StrictJsonError as error:
        LOG.warning("plan %s is not strict JSON: %s", path, error)
        return ParsedPlan(None, (str(error),))


def inspect_plan(path: Path, sources: PlanSources) -> Inspected:
    """Reads the plan file first, so one that is missing fails before any source is opened."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    if not isinstance(sources, PlanSources):
        raise ValueError(f"sources must be PlanSources, got {quoted(sources)}")
    return inspect_parsed(_parse(path), str(path), sources)


def inspect_parsed(parsed: ParsedPlan, path: str, sources: PlanSources) -> Inspected:
    """Checks a plan that was read already, or a document made in memory, as a file is checked."""
    models = sources.models()
    media = MediaChecker(models, sources.runner())
    estimator = Estimator(models, sources.today, UploadedLengths(sources.uploads))
    if parsed.plan is not None:
        # A local reference is priced by the seconds ffprobe reads, as `estimate --plan` does.
        estimator = estimator.with_lengths(PlanFileLengths(parsed.plan, media, estimator.lengths))
    schemas = PlanSchemas(sources.schemas())
    review = PlanChecker(models, estimator, schemas, media).check(parsed)
    return Inspected(path, review, estimator, schemas, models)


def new_problems(before: Inspected, document: dict[str, object], sources: PlanSources) -> list[str]:
    """The problems an edit of the plan file adds: those of the new requests and any that it makes
    for others. The edit is checked from the folder of the file, which relative media count from."""
    parsed = parse_plan(document)
    if parsed.plan is not None and before.review.plan is not None:
        parsed = replace(parsed, plan=replace(parsed.plan, folder=before.review.plan.folder))
    after = inspect_parsed(parsed, before.path, sources)
    known = set(before.review.problems)
    return [each for each in after.review.problems if each not in known]


def status_of(what: Inspected, sources: PlanSources) -> PlanStatus:
    """The ledger against the plan as `plan next` sends it, with its uploads and its faults."""
    if not isinstance(what, Inspected):
        raise ValueError(f"what must be Inspected, got {quoted(what)}")
    if not isinstance(sources, PlanSources):
        raise ValueError(f"sources must be PlanSources, got {quoted(sources)}")
    plan = what.review.plan
    if plan is None:
        raise ValueError("the plan could not be read, so it has no status")
    links = links_for(plan, sources.uploads)
    status = status_as_sent(plan, sources.ledger().snapshot(), what.schemas, links)
    rows, _ = journal_rows(sources.journal)
    status = mark_held(status, journal_qc(rows))
    # Only the ledger knows how long a fetched sound is, so plan check cannot see this one.
    short = ShortRefAudio(what.models).problems(status)
    problems = {
        step: (*what.review.input_problems.get(step, ()), *short.get(step, ()))
        for step in {*what.review.input_problems, *short}
    }
    return replace(
        status,
        input_problems=problems,
        uploads_intact=links is None or links.intact,
    )
