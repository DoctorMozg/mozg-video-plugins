"""`falkit judge offer`: an insert or an extension of a flagged take, each at a size and a price."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.estimate import Estimate, Estimator
from falkit.estimate_core import usd
from falkit.estimate_h3_edit import CONTINUATION
from falkit.judge_actions import FileChoice, file_of
from falkit.judge_context import JudgeContext
from falkit.judge_record import filed_record
from falkit.ledger_cli_write import Refusal
from falkit.models import Models, UnpricedError
from falkit.plan_model import Step
from falkit.report_json import to_json

LOG = logging.getLogger(__name__)

INSERT_ENDPOINT = "minimax/h3-max/insert-video"
EXTEND_ENDPOINT = "minimax/h3-max/extend-video"
_RATE_PREFIX = "usd_per_second."
# "720p" or "1080P": the lines of a size; a size such as "2K" matches only by its name.
_LINES = re.compile(r"([1-9][0-9]{2,3})[pP]")


@dataclass(frozen=True)
class Repair:
    name: str
    endpoint: str
    what: str
    # What the request holds besides its size: an extension comes back as a continuation clip.
    sent: tuple[tuple[str, str], ...] = ()


INSERT = Repair("insert", INSERT_ENDPOINT, "a new scene in place of a stretch of the take")
EXTEND = Repair(
    "extend",
    EXTEND_ENDPOINT,
    "a continuation after the take's end",
    (("output", CONTINUATION),),
)


@dataclass(frozen=True)
class OfferOptions:
    as_json: bool
    accepted: str | None = None
    which: FileChoice = field(default_factory=FileChoice)


@dataclass(frozen=True)
class Offer:
    """A repair at a size and its price, or why it is not offered (`estimate` is then None)."""

    repair: Repair
    resolution: str | None
    how: str
    estimate: Estimate | None = None


def lines_of(size: str) -> int | None:
    found = _LINES.fullmatch(size)
    return None if found is None else int(found.group(1))


def fitting(sizes: tuple[str, ...], planned: str) -> str | None:
    """The size named as the take is, else the smallest as tall; None where none is."""
    for size in sizes:
        if size.lower() == planned.lower():
            return size
    wanted = lines_of(planned)
    if wanted is None:
        return None
    tall = [(lines, size) for size in sizes if (lines := lines_of(size)) is not None]
    big_enough = [(lines, size) for lines, size in tall if lines >= wanted]
    return min(big_enough)[1] if big_enough else None


def planned_size(step: Step, models: Models) -> tuple[str | None, str]:
    """The size the plan asks of the take, and where it comes from."""
    asked = step.input.get("resolution")
    if isinstance(asked, str) and asked.strip():
        return asked, f"the take's {asked}"
    try:
        default = models.model_for(step.endpoint).optional_fact("default_resolution")
    except UnpricedError:
        default = None
    if default is None:
        return None, "the take, which names no resolution"
    return default.text(), f"the take's {default.text()}, its endpoint's default"


def _sizes(models: Models, endpoint: str) -> tuple[str, ...]:
    return tuple(models.model_for(endpoint).facts_under(_RATE_PREFIX))


def offer(
    models: Models,
    estimator: Estimator,
    repair: Repair,
    planned: tuple[str | None, str],
    accepted: str | None,
    seconds: float | None = None,
) -> Offer:
    """At the size that fits the plan; where none fits, only at the size the person accepts.
    `seconds` asks for that many seconds of new footage; none leaves the endpoint's default."""
    sizes = _sizes(models, repair.endpoint)
    size, source = planned
    fits = None if size is None else fitting(sizes, size)
    if fits is not None:
        return _priced(estimator, repair, fits, f"which fits {source}", seconds)
    taken = next((each for each in sizes if accepted and each.lower() == accepted.lower()), None)
    if taken is not None:
        return _priced(estimator, repair, taken, f"which the person accepted for {source}", seconds)
    LOG.info("no %s offered: none of %s fits %s", repair.name, ", ".join(sizes), source)
    return Offer(
        repair,
        None,
        f"not offered: it comes out at {' or '.join(sizes)}, and none fits {source}; on the "
        f"person's yes to a smaller {repair.name}, run again with --accept {sizes[-1]}",
    )


def _priced(
    estimator: Estimator, repair: Repair, size: str, how: str, seconds: float | None
) -> Offer:
    payload: dict[str, object] = {"resolution": size, **dict(repair.sent)}
    if seconds is not None:
        payload["duration"] = seconds
    try:
        estimate = estimator.estimate(repair.endpoint, payload)
    except UnpricedError as error:
        LOG.warning("no price for a %s at %s: %s", repair.name, size, error)
        return Offer(repair, None, f"not offered: at {size} it cannot be priced: {error}")
    return Offer(repair, size, how, estimate)


def require_flag(ctx: JudgeContext, options: OfferOptions) -> str:
    """The take's file name; its record must decide flag."""
    if ctx.step.kind != "video":
        raise Refusal(f"{ctx.step.id} makes {ctx.step.kind}; only a take is offered a repair")
    judged = file_of(ctx, options.which)
    filed = filed_record(judged.path, judged.sha256)
    decided = "no record" if filed is None else f"a record deciding {filed.decision}"
    if filed is None or filed.decision != "flag":
        raise Refusal(
            f"nothing is offered: {judged.path.name} has {decided}; an insert or an extension "
            "is offered for a take that is flagged"
        )
    return judged.path.name


def offer_text(name: str, step_id: str, offers: tuple[Offer, ...]) -> str:
    lines = [
        f"offered for {name} (request {step_id}, flagged); the person decides, and nothing is "
        "added to the plan:"
    ]
    for each in offers:
        repair = each.repair
        if each.estimate is None:
            lines.append(f"  {repair.name}: {each.how}")
            continue
        lines.append(
            f"  {repair.name} at {each.resolution} ({repair.endpoint}), {each.how}: {repair.what}; "
            f"expected {usd(each.estimate.expected_usd)}, worst case "
            f"{usd(each.estimate.worst_case_usd)}"
        )
        lines += [f"    {line}" for line in each.estimate.lines]
    lines.append("  note: neither repair has been tried on a billed call (UNTESTED)")
    return "\n".join(lines) + "\n"


def offer_document(name: str, step_id: str, offers: tuple[Offer, ...]) -> dict[str, object]:
    found: list[dict[str, object]] = []
    for each in offers:
        entry: dict[str, object] = {"repair": each.repair.name, "endpoint": each.repair.endpoint}
        if each.estimate is None:
            found.append(entry | {"offered": False, "why": each.how})
            continue
        found.append(
            entry
            | {
                "offered": True,
                "resolution": each.resolution,
                "how": each.how,
                "expected_usd": each.estimate.expected_usd,
                "worst_case_usd": each.estimate.worst_case_usd,
                "lines": list(each.estimate.lines),
            }
        )
    return {"file": name, "request": step_id, "offers": found}


def run_offer(ctx: JudgeContext, options: OfferOptions, out: TextIO) -> int:
    name = require_flag(ctx, options)
    models, estimator = ctx.sources.models(), ctx.inspected.estimator
    planned = planned_size(ctx.step, models)
    offers = tuple(
        offer(models, estimator, repair, planned, options.accepted) for repair in (INSERT, EXTEND)
    )
    if options.as_json:
        out.write(to_json(offer_document(name, ctx.step.id, offers)))
    else:
        out.write(offer_text(name, ctx.step.id, offers))
    return EXIT_OK
