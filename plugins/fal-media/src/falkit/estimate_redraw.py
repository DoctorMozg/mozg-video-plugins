"""The money kept back for redraws: what a plan could cost if every picture and take is redrawn."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from falkit.estimate_render import Outcome, Priced
from falkit.estimate_reserve import RedrawLine, RedrawReserve
from falkit.judge_chain import redraws_in_chain
from falkit.judge_standing import MAX_REDRAWS
from falkit.plan_model import Plan
from falkit.plan_redraws import REDRAWN_KINDS

LOG = logging.getLogger(__name__)


def redraw_reserve(plan: Plan, outcomes: Sequence[Outcome]) -> RedrawReserve:
    """Each picture or take that is no fix or redraw may be drawn again as often as is left.

    A redraw costs what its root costs, so the root's own worst case is the price. The redraws
    already in the plan are priced as requests and are taken off what is left.
    """
    priced = {outcome.name: outcome for outcome in outcomes}
    lines: list[RedrawLine] = []
    notes: list[str] = []
    for step in plan.steps:
        if step.kind not in REDRAWN_KINDS or step.fixes is not None or step.redraws is not None:
            continue
        left = MAX_REDRAWS - redraws_in_chain(plan, step)
        if left <= 0:
            continue
        outcome = priced.get(step.id)
        if not isinstance(outcome, Priced):
            reason = "no price was given" if outcome is None else outcome.problem
            LOG.warning("the redraws of %s cannot be priced: %s", step.id, reason)
            notes.append(f"{step.id}: its redraws cannot be priced ({reason})")
            continue
        lines.append(RedrawLine(step.id, left, outcome.estimate.worst_case_usd))
    return RedrawReserve(tuple(lines), tuple(notes))
