"""The `redraws` of a plan: a request names the earlier request whose output it draws again."""

from __future__ import annotations

from falkit.judge_chain import chain_root, redraws_in_chain
from falkit.judge_standing import MAX_REDRAWS
from falkit.plan_model import Plan, Step

REDRAWN_KINDS = ("image", "video")


def redraw_problems(plan: Plan) -> tuple[str, ...]:
    """What is wrong with the requests that redraw something, in file order; empty when sound."""
    found = (_problem(plan, step, step.redraws) for step in plan.steps if step.redraws is not None)
    return tuple(problem for problem in found if problem is not None)


def _problem(plan: Plan, step: Step, target: str) -> str | None:
    if step.kind not in REDRAWN_KINDS:
        return (
            f"{step.id}: redraws is set, but the request makes {step.kind}; "
            "only an image or a take is redrawn"
        )
    if target == step.id:
        return f"{step.id}: redraws names itself"
    drawn = plan.step(target)
    if drawn is None:
        return f"{step.id}: redraws names {target}, but no request has that id"
    if drawn.kind != step.kind:
        return (
            f"{step.id}: redraws names {target}, which makes {drawn.kind}, "
            f"and a request that makes {step.kind} draws only its own kind again"
        )
    if drawn.index > step.index:
        return (
            f"{step.id}: redraws names {target}, which comes later in the plan; "
            "a redraw stands after the request it draws again"
        )
    return None


def redraw_cap_notes(plan: Plan) -> tuple[str, ...]:
    """A note for each chain that holds more redraws than the cap; a restage set through
    `redraws` counts as one, since it takes the chain's place the same way."""
    roots = {chain_root(plan, step).id: step for step in plan.steps if step.redraws}
    return tuple(
        f"{root}: its chain holds {held} redraws, over the cap of {MAX_REDRAWS} (a restage set "
        "through redraws counts); no further redraw of it is made, judge flags it for the person"
        for root, step in roots.items()
        if (held := redraws_in_chain(plan, step)) > MAX_REDRAWS
    )


def cover_problems(plan: Plan) -> tuple[str, ...]:
    """A `shows.cover` on a request that makes no picture; only an image can be a cover."""
    return tuple(
        f"{step.id}: shows.cover is set, but the request makes {step.kind}; only an image "
        "can be a cover"
        for step in plan.steps
        if step.kind != "image" and step.shows is not None and step.shows.cover is not None
    )


def motion_problems(plan: Plan) -> tuple[str, ...]:
    """A `shows.motion` on a request that makes no take; only a take has motion to judge."""
    return tuple(
        f"{step.id}: shows.motion is set, but the request makes {step.kind}; "
        "only a video has motion"
        for step in plan.steps
        if step.kind != "video" and step.shows is not None and step.shows.motion is not None
    )
