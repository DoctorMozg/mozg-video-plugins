"""The `falkit estimate` command: prices one request or a whole plan before anything runs."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.estimate import Estimator
from falkit.estimate_judge import judge_reserve
from falkit.estimate_redraw import redraw_reserve
from falkit.estimate_relip import relip_reserve
from falkit.estimate_render import (
    Outcome,
    Priced,
    Quotes,
    Unpriced,
    estimate_document,
    outcome_text,
    plan_document,
    plan_text,
    stale_notice,
)
from falkit.estimate_reserve import CandidateLine, CandidateTakes
from falkit.fetch_process import SubprocessRunner
from falkit.handle_cost import handles_document, handles_text, plan_handles
from falkit.ledger import Ledger, LedgerFactory
from falkit.media_files import sha256_of
from falkit.models import Models, UnpricedError
from falkit.plan_candidates import CandidateCount, candidate_count, key_steps
from falkit.plan_defaults import resolve_plan
from falkit.plan_loader import read_plan
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan, Step
from falkit.plan_schema import PlanSchemas, SchemasFactory
from falkit.plan_sources import RunnerFactory
from falkit.price_compare import Comparison, LivePrices
from falkit.report_json import to_json
from falkit.schemas import PinnedSchemas
from falkit.seen_prices import SavedPrices
from falkit.strict_json import loads_strict, read_json_file
from falkit.text import quoted
from falkit.upload_lengths import PlanFileLengths, UploadedLengths
from falkit.upload_records import UploadRecords

LOG = logging.getLogger(__name__)

EstimatorFactory = Callable[[], Estimator]
PricesFactory = Callable[[Models], LivePrices]


def load_prices(models: Models) -> LivePrices:
    return LivePrices(SavedPrices.at_default_home(), models)


def load_estimator() -> Estimator:
    return Estimator(Models.load(), lengths=UploadedLengths(UploadRecords.at_default_home))


def _inline_json(text: str) -> object:
    try:
        return loads_strict(text)
    except ValueError as error:
        raise ValueError(f"--input is not valid JSON: {error}") from error


def read_input(inline: str | None, path: Path | None) -> Mapping[str, object]:
    """The request input from the command line or from a file; none given is an empty input."""
    if inline is not None:
        document, where = _inline_json(inline), "--input"
    elif path is not None:
        document, where = read_json_file(path, "request input"), f"the request input {path}"
    else:
        return {}
    if not isinstance(document, dict):
        raise ValueError(f"{where} must hold a JSON object, got {quoted(document)}")
    return document


def price_plan(plan: Plan, estimator: Estimator, schemas: PlanSchemas) -> list[Outcome]:
    """Prices every request as `plan next` offers it: a default the endpoint does not take is
    not in the input.
    """
    ready = resolve_plan(plan, schemas).plan
    return [_price(estimator, step) for step in ready.steps]


def saved_quotes(prices: LivePrices, outcomes: Sequence[Outcome]) -> Quotes:
    """What fal last quoted for each endpoint, under the first outcome that names it; a damaged
    store gives none, since quotes only add to the bundled price.
    """
    quotes: dict[str, Comparison] = {}
    seen: set[str] = set()
    for outcome in outcomes:
        if not isinstance(outcome, Priced) or outcome.endpoint in seen:
            continue
        seen.add(outcome.endpoint)
        try:
            found = prices.compare(outcome.endpoint, outcome.estimate.facts)
        except Exception:
            LOG.warning("the saved price of %s could not be read", outcome.endpoint, exc_info=True)
            continue
        if found is not None:
            quotes[outcome.name] = found
    return quotes


def _price(estimator: Estimator, step: Step) -> Outcome:
    try:
        return Priced(step.id, estimator.estimate(step.endpoint, step.input))
    except UnpricedError as error:
        LOG.info("the request %s cannot be priced: %s", step.id, error)
        return Unpriced(step.id, step.endpoint, str(error))


def candidate_takes(
    plan: Plan, outcomes: Sequence[Outcome], count: CandidateCount
) -> CandidateTakes:
    """The takes past the first of each key request, each at the price of the request."""
    keys = key_steps(plan)
    takes = CandidateTakes(count.n, count.row is None, len(keys))
    more = count.n - 1
    if more == 0:
        return takes
    priced = {outcome.name: outcome for outcome in outcomes}
    lines: list[CandidateLine] = []
    notes: list[str] = []
    for step in keys:
        outcome = priced.get(step.id)
        if not isinstance(outcome, Priced):
            reason = "no price was given" if outcome is None else outcome.problem
            LOG.warning("the candidates of %s cannot be priced: %s", step.id, reason)
            notes.append(f"{step.id}: its candidates cannot be priced ({reason})")
            continue
        estimate = outcome.estimate
        lines.append(CandidateLine(step.id, more, estimate.expected_usd, estimate.worst_case_usd))
    return replace(takes, lines=tuple(lines), notes=tuple(notes))


class EstimateCommand:
    name = "estimate"
    summary = "price a request or a whole plan before anything runs; nothing is sent to fal"

    def __init__(
        self,
        estimator: EstimatorFactory = load_estimator,
        schemas: SchemasFactory = PinnedSchemas,
        ledger: LedgerFactory = Ledger.at_default_home,
        runner: RunnerFactory = SubprocessRunner,
        prices: PricesFactory = load_prices,
    ) -> None:
        # The price data and the schemas are read when a run needs them, not when it is built.
        self._estimator = estimator
        self._schemas = schemas
        self._ledger = ledger
        self._runner = runner
        self._prices = prices

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        what = parser.add_mutually_exclusive_group(required=True)
        what.add_argument(
            "--plan", type=Path, metavar="FILE", help="price every request of this plan.json"
        )
        what.add_argument("--endpoint", metavar="ID", help="price one request to this endpoint")
        given = parser.add_mutually_exclusive_group()
        given.add_argument(
            "--input", metavar="JSON", help="the input of that request, as JSON text"
        )
        given.add_argument(
            "--input-file", type=Path, metavar="FILE", help="the input of that request, from a file"
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.plan is not None:
            return self._run_plan(args, out, err)
        return self._run_request(args, out, err)

    def _run_request(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        payload = read_input(args.input, args.input_file)
        estimator = self._estimator()
        estimate = estimator.estimate(args.endpoint, payload)
        outcome = Priced(args.endpoint, estimate)
        quote = saved_quotes(self._prices(estimator.models), [outcome]).get(outcome.name)
        if args.json:
            out.write(to_json(estimate_document(estimate, quote)))
        else:
            out.write(outcome_text(outcome, quote))
        err.write(stale_notice([outcome]))
        return EXIT_OK

    def _run_plan(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.input is not None or args.input_file is not None:
            raise ValueError("--input and --input-file go with --endpoint, not with --plan")
        plan = read_plan(args.plan)
        # A local reference video is priced by the seconds ffprobe reads, as `plan check` does.
        estimator = self._estimator()
        media = MediaChecker(estimator.models, self._runner())
        estimator = estimator.with_lengths(PlanFileLengths(plan, media, estimator.lengths))
        schemas = PlanSchemas(self._schemas())
        outcomes = price_plan(plan, estimator, schemas)
        reserve = judge_reserve(plan, estimator, schemas)
        redraws = redraw_reserve(plan, outcomes)
        relips = relip_reserve(plan, estimator.models)
        candidates = self._candidates(plan, args.plan, outcomes)
        handles = plan_handles(plan, outcomes)
        quotes = saved_quotes(self._prices(estimator.models), outcomes)
        if args.json:
            document = plan_document(
                str(args.plan),
                outcomes,
                reserve,
                redraws,
                relips,
                candidates=candidates,
                quotes=quotes,
            )
            if handles:
                document["handles"] = handles_document(handles)
            shown = to_json(document)
        else:
            text = plan_text(
                outcomes, reserve, redraws, relips, candidates=candidates, quotes=quotes
            )
            shown = text + handles_text(handles)
        out.write(shown)
        err.write(stale_notice(outcomes))
        unpriced = sum(isinstance(outcome, Unpriced) for outcome in outcomes)
        if unpriced:
            LOG.warning(
                "%d of the %d requests in %s cannot be priced", unpriced, len(outcomes), args.plan
            )
            return EXIT_FAILED
        return EXIT_OK

    def _candidates(
        self, plan: Plan, path: Path, outcomes: Sequence[Outcome]
    ) -> CandidateTakes | None:
        """None for a plan with no key request: it prices as before and reads no ledger."""
        if not key_steps(plan):
            return None
        count = candidate_count(self._ledger().snapshot(), plan.plan_id, sha256_of(path)[0])
        LOG.info("plan %s: %d take(s) of each key request", plan.plan_id, count.n)
        return candidate_takes(plan, outcomes, count)
