"""What the `write` actions share: the plan read once, a request of it and its model's profile."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from falkit.ledger_cli_write import Refusal
from falkit.plan_inspect import Inspected, inspect_plan, status_of
from falkit.plan_model import Plan, Step
from falkit.plan_sources import PlanSources
from falkit.plan_status import PlanStatus
from falkit.text import clipped, quoted
from falkit.write_profiles import WriterProfile, profile_for

LOG = logging.getLogger(__name__)
WRITTEN_KINDS = ("image", "video")
_IDS_SHOWN = 8


@dataclass(frozen=True)
class WriteContext:
    path: Path
    inspected: Inspected
    plan: Plan
    step: Step
    status: PlanStatus
    profile: WriterProfile

    @property
    def draft(self) -> str:
        prompt = self.step.input.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise Refusal(f"{self.step.id} has no prompt text for a writer to rewrite")
        return prompt


def open_plan(sources: PlanSources, path: Path) -> tuple[Inspected, Plan]:
    """The plan must read; its other problems do not stop a look at one request."""
    what = inspect_plan(path, sources)
    plan = what.review.plan
    if plan is None:
        LOG.warning("plan %s does not read: %d fault(s)", path, len(what.review.problems))
        raise Refusal(f"the plan {path} does not fit the contract; `falkit plan check` lists why")
    return what, plan


def writable(plan: Plan, step: Step) -> WriterProfile:
    """The profile of a request a writer can write for, or the reason it cannot."""
    if step.kind not in WRITTEN_KINDS:
        raise Refusal(f"{step.id} makes {step.kind}; only a picture or a take has a written prompt")
    profile = profile_for(step.endpoint)
    if profile is None:
        raise Refusal(f"{step.id} goes to {step.endpoint}, which no prompt writer knows")
    return profile


def step_of(plan: Plan, step_id: str) -> Step:
    if not step_id.strip():
        raise ValueError("--step needs a request id")
    step = plan.step(step_id)
    if step is None:
        ids = ", ".join(clipped(each.id, 40) for each in plan.steps[:_IDS_SHOWN])
        more = ", ..." if len(plan.steps) > _IDS_SHOWN else ""
        raise Refusal(f"the plan has no request {quoted(step_id)}; its requests are {ids}{more}")
    return step


def load_context(sources: PlanSources, path: Path, step_id: str) -> WriteContext:
    what, plan = open_plan(sources, path)
    step = step_of(plan, step_id)
    profile = writable(plan, step)
    return WriteContext(path, what, plan, step, status_of(what, sources), profile)
