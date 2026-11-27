"""Chains of fixes, redraws and repairs in a plan, and the requests that build on a picture."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from falkit.journal_calls import join
from falkit.journal_rows import Row
from falkit.plan_input import dependencies_in
from falkit.plan_model import Plan, Step
from falkit.plan_status import PlanStatus
from falkit.text import quoted

LOG = logging.getLogger(__name__)


def _parent(step: Step) -> str | None:
    """The request this one fixes, draws again or mends in place; a request does one at most."""
    if step.fixes is not None:
        return step.fixes
    if step.redraws is not None:
        return step.redraws
    return None if step.repairs is None else step.repairs.of


def chain_root(plan: Plan, step: Step) -> Step:
    """The first request of the chain: follow `fixes`, `redraws` and `repairs` back to the end."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    seen = {step.id}
    here = step
    while (parent := _parent(here)) is not None:
        found = plan.step(parent)
        if found is None or found.id in seen:
            # A broken or looping chain is a fault `plan check` names; here the walk just stops.
            break
        seen.add(found.id)
        here = found
    return here


def fixes_in_chain(plan: Plan, step: Step) -> int:
    """How many fixes the chain of `step` holds, whichever picture of it they repair."""
    root = chain_root(plan, step).id
    return sum(
        1 for each in plan.steps if each.fixes is not None and chain_root(plan, each).id == root
    )


def redraws_in_chain(plan: Plan, step: Step) -> int:
    """How many redraws the chain of `step` holds, whichever request of it they draw again."""
    root = chain_root(plan, step).id
    return sum(
        1 for each in plan.steps if each.redraws is not None and chain_root(plan, each).id == root
    )


def chain_members(plan: Plan, step: Step) -> tuple[Step, ...]:
    """The root of the chain of `step` and every fix, redraw and repair of it, in file order."""
    root = chain_root(plan, step)
    return tuple(each for each in plan.steps if chain_root(plan, each).id == root.id)


def later_in_chain(plan: Plan, step: Step) -> tuple[str, ...]:
    """The ids of the chain's requests that stand after `step`: its output has been replaced."""
    return tuple(each.id for each in chain_members(plan, step) if each.index > step.index)


def superseded_roots(status: PlanStatus, rows: Sequence[Row]) -> frozenset[str]:
    """The requests drawn again by a redraw whose standing take passed: the redraw's take is the
    one the cut uses, so the earlier take is neither judged nor gap-checked any more."""
    own = [row for row in rows if "join" not in row.fields]
    said = {call.call: call.standing() for call in join(own)}
    plan = status.plan
    found: set[str] = set()
    for item in status.steps:
        redraw, standing = item.step, item.chosen
        if redraw.redraws is None or standing is None or standing.entry.state != "verified":
            continue
        if said.get(standing.entry.tool_use_id) != "pass":
            continue
        found.update(
            member.id
            for member in chain_members(plan, redraw)
            if member.kind == "video" and member.index < redraw.index
        )
    return frozenset(found)


def has_fix(plan: Plan, step: Step) -> bool:
    """Whether some request already repairs this picture."""
    return any(each.fixes == step.id for each in plan.steps)


def holders_of(plan: Plan, step_id: str) -> tuple[Step, ...]:
    """The requests whose input takes the output of `step_id` by `@ref:`, `@tail:` or `@part:`."""
    return tuple(
        each for each in plan.steps if any(r.target == step_id for r in dependencies_in(each.input))
    )


def build_on(plan: Plan, step_id: str) -> tuple[Step, ...]:
    """Every request that takes the picture of `step_id`, directly or through others.

    Only what the input uses counts (`@ref:`, `@tail:`, `@part:`): a `depends_on` that no input
    uses orders the work and takes nothing from the picture.
    """
    found: dict[str, Step] = {}
    wanted = [step_id]
    while wanted:
        target = wanted.pop()
        for each in plan.steps:
            if each.id in found or each.id == step_id:
                continue
            if any(r.target == target for r in dependencies_in(each.input)):
                found[each.id] = each
                wanted.append(each.id)
    return tuple(each for each in plan.steps if each.id in found)


def with_calls(status: PlanStatus, steps: tuple[Step, ...]) -> tuple[str, ...]:
    """The ids of those requests that have a call of their input, in order; a call proven sent
    with another input (an older plan's, say) took nothing of this plan, so moving loses none."""
    called: list[str] = []
    for each in steps:
        item = status.status_of(each.id)
        if item is None:
            continue
        # An input that waits on a request or on an upload record cannot prove its calls differ.
        unproven = item.altered and (item.waiting_for or item.unrecorded)
        if item.takes or unproven:
            called.append(each.id)
    return tuple(called)


def free_id(status: PlanStatus, root: Step, word: str, first: int) -> tuple[str, int]:
    """`<root>-<word><n>` for the first n from `first` that no request of the plan and no call of
    the ledger already holds, with that n; a re-exported plan may reuse ids that were paid for."""
    number = first
    name = f"{root.id}-{word}{number}"
    while status.plan.step(name) is not None or status.has_calls_named(name):
        LOG.info("%s is taken by the plan or the ledger, so the next number is tried", name)
        number += 1
        name = f"{root.id}-{word}{number}"
    return name, number
