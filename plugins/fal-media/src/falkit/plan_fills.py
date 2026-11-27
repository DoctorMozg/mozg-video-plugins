"""The `fills` of a plan: a take that fills a gap names the request whose picture it follows."""

from __future__ import annotations

from falkit.plan_model import Plan


def fill_problems(plan: Plan) -> tuple[str, ...]:
    """What is wrong with the requests that fill a gap, in file order; empty when all is sound."""
    found: list[str] = []
    for position, step in enumerate(plan.steps):
        if step.fills is None:
            continue
        target = step.fills.after
        parent = plan.step(target)
        if target == step.id:
            found.append(f"{step.id}: fills names itself")
        elif parent is None:
            found.append(f"{step.id}: fills names {target}, but no request has that id")
        elif parent.kind != "video":
            found.append(
                f"{step.id}: fills names {target}, which makes {parent.kind}; "
                "only a take has a kept picture"
            )
        elif parent.fills is not None:
            found.append(
                f"{step.id}: fills names {target}, which is a fill itself; "
                "fill after the shot's own request"
            )
        elif parent.index > position:
            found.append(f"{step.id}: fills names {target}, which comes later in the plan")
    return tuple(found)
