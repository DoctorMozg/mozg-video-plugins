"""Plan defaults by schema: a default goes into a request only where its endpoint takes it."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace

from falkit.inputs import ROOT, InputProblem, check_input
from falkit.inputs_values import shown, values_text
from falkit.plan_input import default_fields
from falkit.plan_model import Defaults, Plan, Step
from falkit.plan_schema import PlanSchemas
from falkit.schemas_input import InputSchema
from falkit.text import quoted

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Resolved:
    """A plan as it will be sent: its inputs hold the defaults their endpoints take."""

    plan: Plan
    notes: tuple[str, ...]


def _refusal(schema: InputSchema, field: str, problem: InputProblem | None) -> str | None:
    """Why the endpoint takes no default in this field, in the words of a note; None if it does."""
    # An open schema lets an undeclared field pass the input check, but nothing says it is read.
    if not schema.has_field(field):
        return f"has no field {field}"
    if problem is None:
        return None
    allowed = schema.values(field)
    if allowed:
        return f"allows only {values_text(allowed)}"
    return f"does not take it: {problem.message}"


def _judge(
    step: Step, wanted: Mapping[str, object], schema: InputSchema
) -> tuple[dict[str, object], list[str]]:
    """Which wanted defaults the endpoint takes, and a note for each it does not."""
    # One check of the whole input, so a problem at a default's path is that default's own.
    refused: dict[str, InputProblem] = {}
    for found in check_input(schema, {**step.input, **wanted}):
        refused.setdefault(found.path, found)
    taken: dict[str, object] = {}
    notes: list[str] = []
    for field, value in wanted.items():
        reason = _refusal(schema, field, refused.get(f"{ROOT}/{field}"))
        if reason is None:
            taken[field] = value
            continue
        LOG.info(
            "request %s: the plan default %s is left out, %s %s",
            step.id,
            field,
            step.endpoint,
            reason,
        )
        notes.append(
            f"{step.id}: the plan default {field} {shown(value)} is left out; "
            f"{step.endpoint} {reason}"
        )
    return taken, notes


def _defaults_of(
    step: Step, defaults: Defaults, schemas: PlanSchemas
) -> tuple[dict[str, object], list[str]]:
    wanted = default_fields(step, defaults)
    if not wanted:
        return {}, []
    schema = schemas.find(step.endpoint)
    if schema is None:
        # Without a schema nothing says the endpoint takes the field; the check names the fault.
        LOG.info("request %s: no plan default is put in, %s has no schema", step.id, step.endpoint)
        return {}, []
    return _judge(step, wanted, schema)


def resolve_plan(plan: Plan, schemas: PlanSchemas) -> Resolved:
    """The plan with each default put into the requests whose endpoint takes it."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    if not isinstance(schemas, PlanSchemas):
        raise ValueError(f"schemas must be PlanSchemas, got {quoted(schemas)}")
    steps: list[Step] = []
    notes: list[str] = []
    for step in plan.steps:
        taken, left_out = _defaults_of(step, plan.defaults, schemas)
        steps.append(replace(step, input={**step.input, **taken}) if taken else step)
        notes += left_out
    if notes:
        LOG.info("plan %s: %d plan default(s) left out of the requests", plan.plan_id, len(notes))
    return Resolved(replace(plan, steps=tuple(steps), defaults=Defaults()), tuple(notes))
