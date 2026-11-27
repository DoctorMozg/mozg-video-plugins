"""The pinned schemas as the plan commands read them: one per endpoint, and the marker fact."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable

from falkit.inputs_catalog import SchemaSource
from falkit.plan_input import (
    MARKER_FIELD,
    MIN_SEEDS,
    SEED_FIELD,
    SEED_HIGH,
    SEED_LOW,
    TEXT_SLOT,
    MarkerSlot,
    SeedRange,
    episode_scope,
)
from falkit.plan_model import Plan
from falkit.schemas_index import SchemaDataError
from falkit.schemas_input import InputSchema
from falkit.text import quoted
from falkit.validate import require_text

LOG = logging.getLogger(__name__)

# Opened when a run needs the schemas, so a run that fails earlier never reads them.
SchemasFactory = Callable[[], SchemaSource]


class PlanSchemas:
    """The schemas one run reads, each endpoint's once, so every check of a run sees the same."""

    def __init__(self, source: SchemaSource) -> None:
        self._source = source
        self._found: dict[str, InputSchema | SchemaDataError] = {}

    def schema(self, endpoint: str) -> InputSchema:
        """The input schema of an endpoint; one with no pinned schema that can be read raises."""
        require_text(endpoint, "endpoint")
        if endpoint not in self._found:
            self._found[endpoint] = self._read(endpoint)
        found = self._found[endpoint]
        if isinstance(found, SchemaDataError):
            raise found
        return found

    def find(self, endpoint: str) -> InputSchema | None:
        """The input schema, or None where `schema` raises; the caller then judges without it."""
        try:
            return self.schema(endpoint)
        except SchemaDataError:
            return None

    def marker_slot(self, endpoint: str) -> MarkerSlot | None:
        """Where a take's marker goes: `end_user_id`, else a whole-number `seed` with room."""
        schema = self.find(endpoint)
        if schema is None:
            return None
        if schema.has_field(MARKER_FIELD):
            return TEXT_SLOT
        seeds = seed_range(schema)
        return None if seeds is None else MarkerSlot(SEED_FIELD, seeds)

    def marked(self, plan: Plan) -> dict[str, MarkerSlot]:
        """Where the endpoints of the plan's requests take the marker, by endpoint."""
        if not isinstance(plan, Plan):
            raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
        scope = episode_scope(plan.plan_id)
        slots = {step.endpoint: self.marker_slot(step.endpoint) for step in plan.steps}
        return {
            endpoint: slot.scoped(scope) for endpoint, slot in slots.items() if slot is not None
        }

    def _read(self, endpoint: str) -> InputSchema | SchemaDataError:
        try:
            schema = self._source.input_schema(endpoint)
        except SchemaDataError as error:
            LOG.warning("no pinned schema of %s can be read: %s", endpoint, error)
            return error
        except ValueError as error:
            # An id the pinned data cannot spell is the same fault for a plan: no schema to read.
            LOG.warning("no pinned schema of %s can be read: %s", endpoint, error)
            return SchemaDataError(str(error))
        LOG.debug("the pinned schema of %s was read, %d days old", endpoint, schema.age_days)
        return schema


def seed_range(schema: InputSchema) -> SeedRange | None:
    """The seeds a schema allows within the marker's range; None without a whole-number `seed`."""
    if not schema.has_field(SEED_FIELD) or "integer" not in schema.types(SEED_FIELD):
        return None
    if schema.needs(SEED_FIELD) is not None:
        # A marker seed would go into every input, also those without the field it needs.
        LOG.info("the seed of %s is only taken with %s", schema.endpoint, schema.needs(SEED_FIELD))
        return None
    low = max([SEED_LOW, *(math.ceil(n) for n in schema.limits(SEED_FIELD, "minimum"))])
    low = max([low, *(math.floor(n) + 1 for n in schema.limits(SEED_FIELD, "exclusiveMinimum"))])
    high = min([SEED_HIGH, *(math.floor(n) for n in schema.limits(SEED_FIELD, "maximum"))])
    high = min([high, *(math.ceil(n) - 1 for n in schema.limits(SEED_FIELD, "exclusiveMaximum"))])
    if high - low + 1 < MIN_SEEDS:
        LOG.info("the seed of %s allows too few values to mark a take", schema.endpoint)
        return None
    return SeedRange(low, high)
