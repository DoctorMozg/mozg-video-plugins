"""The requests whose takes a user's `--keep` may be set over: the chain a take belongs to."""

from __future__ import annotations

from falkit.judge_chain import chain_members
from falkit.plan_model import Plan


def chain_step_ids(plan: Plan | None, step_id: str) -> frozenset[str]:
    """The request itself, and with a plan every redraw, fix and repair of its chain and its root.

    Without a plan the chain is unknown, so only the request's own takes count.
    """
    step = None if plan is None else plan.step(step_id)
    if plan is None or step is None:
        return frozenset({step_id})
    return frozenset(each.id for each in chain_members(plan, step))
