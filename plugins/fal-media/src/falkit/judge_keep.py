"""`falkit judge keep`: a fix or redraw that came out worse is dropped and the original stands."""

from __future__ import annotations

import copy
import logging
from dataclasses import dataclass
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.judge_actions import recheck_plan
from falkit.judge_chain import holders_of, later_in_chain, with_calls
from falkit.judge_context import JudgeContext
from falkit.judge_plan_file import read_plan_file, replace_plan_file
from falkit.judge_repoint import position_of, repoint, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step

LOG = logging.getLogger(__name__)

Json = dict[str, object]


@dataclass(frozen=True)
class Kept:
    """What the plan edit did: the request that stands again and the takers moved back to it."""

    original: str
    dropped: str
    moved: tuple[str, ...]


def _original_of(ctx: JudgeContext) -> Step:
    """The request the new one was added after, which is the one it replaced."""
    step, plan = ctx.step, ctx.plan
    if step.redraws is None and step.fixes is None:
        raise Refusal(f"{step.id} is neither a redraw nor a fix, so there is no original to keep")
    if later := later_in_chain(plan, step):
        raise Refusal(f"{', '.join(later)} already stands after {step.id}; keep from that one")
    if step.index == 0:
        raise Refusal(f"{step.id} is the first request of the plan and replaced nothing")
    return plan.steps[step.index - 1]


def _checked_takers(ctx: JudgeContext, original: Step) -> tuple[Step, ...]:
    step, plan = ctx.step, ctx.plan
    takers = holders_of(plan, step.id)
    if called := with_calls(ctx.status, takers):
        raise Refusal(
            f"{', '.join(called)} took the output of {step.id} and already has a call, so it is "
            f"not moved back under them; point it at {original.id} by hand"
        )
    tied = [each.id for each in plan.steps if step.id in (each.fixes, each.redraws)]
    if tied:
        raise Refusal(f"{', '.join(tied)} builds on {step.id}, so it cannot be dropped")
    return takers


def plan_keep(document: Json, ctx: JudgeContext) -> tuple[Json, Kept]:
    """The document without the request, and its takers pointed at the original again."""
    original = _original_of(ctx)
    takers = _checked_takers(ctx, original)
    edited: Json = copy.deepcopy(document)
    requests = requests_of(edited)
    for taker in takers:
        repoint(requests[position_of(requests, taker.id)], ctx.step.id, original.id)
    del requests[position_of(requests, ctx.step.id)]
    return edited, Kept(original.id, ctx.step.id, tuple(each.id for each in takers))


def run_keep(ctx: JudgeContext, out: TextIO) -> int:
    file = read_plan_file(ctx.path)
    edited, kept = plan_keep(file.document, ctx)
    recheck_plan(ctx, edited, "keep of the original")
    replace_plan_file(file, edited)
    LOG.info("kept %s over %s; moved back: %s", kept.original, kept.dropped, kept.moved)
    moved = ", ".join(kept.moved) or "nobody took it"
    out.write(
        f"kept {kept.original}; {kept.dropped} is out of the plan (its calls stay in the ledger "
        f"and its files on disk); pointed back at {kept.original}: {moved}\n"
        f"next: record the faults of {kept.original} with `falkit review --code C "
        "--disposition best_possible`, then `falkit plan check`\n"
    )
    return EXIT_OK
