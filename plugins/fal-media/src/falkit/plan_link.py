"""Links the calls of a plan made before markers were scoped to the plan that wrote them."""

from __future__ import annotations

import logging

from falkit.ledger_entry import Entry
from falkit.ledger_state import LedgerState
from falkit.plan_defaults import resolve_plan
from falkit.plan_input import parse_marker
from falkit.plan_model import Plan
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import seeded_takes

LOG = logging.getLogger(__name__)


def legacy_calls(plan: Plan, state: LedgerState, schemas: PlanSchemas) -> tuple[Entry, ...]:
    """Calls not yet linked whose unscoped marker names a request of the plan on its endpoint,
    oldest first. Only the user's word makes them the plan's: another project may share an id."""
    resolved = resolve_plan(plan, schemas).plan
    slots = {endpoint: slot.scoped(None) for endpoint, slot in schemas.marked(resolved).items()}
    linked = state.links_of(plan.plan_id)
    fresh = [entry for entry in state.entries.values() if entry.tool_use_id not in linked]
    seeded = seeded_takes(resolved, slots, fresh)
    found = []
    for entry in fresh:
        slot = slots.get(entry.endpoint)
        if slot is None:
            continue
        named = (
            seeded.get((entry.endpoint, entry.marker or ""))
            if slot.seeds is not None
            else parse_marker(entry.marker)
        )
        step = None if named is None else resolved.step(named[0])
        if step is not None and step.endpoint == entry.endpoint:
            found.append(entry)
    LOG.info("%d call(s) carry an unscoped marker of plan %s", len(found), plan.plan_id)
    return tuple(sorted(found, key=lambda entry: (entry.started_at, entry.tool_use_id)))
