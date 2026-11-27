"""Sets the input schema that fal last sent for an endpoint beside the one the plugin pinned."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from falkit.inputs_catalog import SchemaSource
from falkit.schemas_diff import SchemaChange, schema_changes
from falkit.schemas_index import SchemaDataError
from falkit.seen_schemas import SavedSchemas

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Drift:
    """What the schema fal sent for an endpoint says against the pinned one, or why nothing."""

    endpoint: str
    saved_on: date | None = None
    pinned_on: date | None = None
    changes: tuple[SchemaChange, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        if self.reason and self.changes:
            raise ValueError("a schema that was not compared cannot have differences")

    @property
    def compared(self) -> bool:
        return not self.reason

    @property
    def drifted(self) -> bool:
        return bool(self.changes)


class SchemaDrift:
    """Compares each saved schema with the pinned one of the same endpoint."""

    def __init__(self, saved: SavedSchemas, pinned: SchemaSource) -> None:
        self._saved = saved
        self._pinned = pinned

    def endpoints(self) -> tuple[str, ...]:
        """The endpoints that have a saved schema answer, sorted."""
        return self._saved.endpoints()

    def check(self, endpoint: str) -> Drift:
        """The differences of the endpoint; a schema that cannot be compared says why instead."""
        try:
            seen = self._saved.latest(endpoint)
        except SchemaDataError as error:
            LOG.info("no saved schema of %s can be read: %s", endpoint, error)
            return Drift(endpoint, reason=str(error))
        try:
            pinned = self._pinned.input_schema(endpoint)
        except SchemaDataError as error:
            LOG.warning("the pinned schema of %s cannot be read: %s", endpoint, error)
            return Drift(endpoint, seen.day, reason=str(error))
        # A pin made after the answer was seen has moved on, so what differs is not drift.
        if seen.day < pinned.fetched_on:
            LOG.info("the answer for %s is older than its pin, so it is not compared", endpoint)
            reason = f"seen {seen.day}, before the schema was pinned on {pinned.fetched_on}"
            return Drift(endpoint, seen.day, pinned.fetched_on, reason=reason)
        return Drift(endpoint, seen.day, pinned.fetched_on, schema_changes(pinned, seen.schema))
