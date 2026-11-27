"""The money kept back for the judge's fixes: what a plan could cost if every still needs repair."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol

from falkit.estimate import Estimate
from falkit.estimate_reserve import JudgeReserve, ReserveLine
from falkit.judge_chain import fixes_in_chain, redraws_in_chain
from falkit.judge_decision import MAX_FIXES
from falkit.judge_edit import EDIT_ENDPOINT, edit_settings
from falkit.models import UnpricedError
from falkit.plan_model import Plan, Step
from falkit.plan_schema import PlanSchemas

LOG = logging.getLogger(__name__)


class Pricer(Protocol):
    def estimate(self, endpoint: str, payload: Mapping[str, object]) -> Estimate: ...


def _edit_price(estimator: Pricer, step: Step, schemas: PlanSchemas) -> float:
    fields = {
        "prompt": "repair",
        "image_urls": ["@ref:picture"],
        **edit_settings(step.input, schemas).fields,
    }
    return estimator.estimate(EDIT_ENDPOINT, {**fields, "num_images": 1}).worst_case_usd


def judge_reserve(plan: Plan, estimator: Pricer, schemas: PlanSchemas) -> JudgeReserve:
    """Each picture that is no fix or redraw may get the edits its chain has not used yet.

    A chain that holds a redraw gets none: the redraw is its last request and takes no edits.
    """
    lines: list[ReserveLine] = []
    notes: list[str] = []
    for step in plan.steps:
        if step.kind != "image" or step.fixes is not None or step.redraws is not None:
            continue
        if redraws_in_chain(plan, step) > 0:
            continue
        left = MAX_FIXES - fixes_in_chain(plan, step)
        if left <= 0:
            continue
        try:
            price = _edit_price(estimator, step, schemas)
        except UnpricedError as error:
            LOG.warning("the edit that would repair %s cannot be priced: %s", step.id, error)
            notes.append(f"{step.id}: its fixes cannot be priced ({error})")
            continue
        lines.append(ReserveLine(step.id, left, price))
    return JudgeReserve(tuple(lines), tuple(notes))
