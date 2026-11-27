"""The `fixes` of a plan: an edit names the picture it repairs and starts from that picture."""

from __future__ import annotations

import logging
from itertools import pairwise

from falkit.plan_input import REF_PREFIX, references_in
from falkit.plan_model import Plan, Step

LOG = logging.getLogger(__name__)


def fix_problems(plan: Plan) -> tuple[str, ...]:
    """What is wrong with the requests that fix a picture, in file order; empty when all is sound.
    A fix of a fix is allowed: the second edits the picture of the first.
    """
    found: list[str] = []
    edges: dict[str, str] = {}
    for step in plan.steps:
        if step.fixes is None:
            continue
        problem = _problem(plan, step, step.fixes)
        if problem is None:
            edges.setdefault(step.id, step.fixes)
        else:
            found.append(problem)
    found.extend(_cycles(plan, edges))
    return tuple(found)


def _problem(plan: Plan, step: Step, target: str) -> str | None:
    if step.kind != "image":
        return f"{step.id}: fixes is set, but the request makes {step.kind}; only an image is fixed"
    if target == step.id:
        return f"{step.id}: fixes names itself"
    fixed = plan.step(target)
    if fixed is None:
        return f"{step.id}: fixes names {target}, but no request has that id"
    if fixed.kind != "image":
        return (
            f"{step.id}: fixes names {target}, which makes {fixed.kind}, and only an image is fixed"
        )
    if target not in {each.target for each in references_in(step.input)}:
        return (
            f"{step.id}: fixes names {target}, but its input holds no {REF_PREFIX}{target}; "
            "the edit starts from the picture it repairs"
        )
    return None


def _cycles(plan: Plan, edges: dict[str, str]) -> list[str]:
    """One message for each loop of fixes, found from the first of its requests in file order."""
    told: set[frozenset[str]] = set()
    found: list[str] = []
    for step in plan.steps:
        loop = _loop_from(step.id, edges)
        if loop is None or frozenset(loop) in told:
            continue
        told.add(frozenset(loop))
        LOG.debug("fix cycle through %s", ", ".join(loop))
        chain = ", ".join(f"{a} fixes {b}" for a, b in pairwise([*loop, loop[0]]))
        found.append(f"fix cycle: {chain}")
    return found


def _loop_from(start: str, edges: dict[str, str]) -> list[str] | None:
    """The requests of the loop that `start` fixes round to, or None if its chain ends elsewhere."""
    walked = [start]
    here = edges.get(start)
    while here is not None and here not in walked:
        walked.append(here)
        here = edges.get(here)
    return walked if here == start else None
