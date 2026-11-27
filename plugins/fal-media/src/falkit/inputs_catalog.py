"""The endpoints that can be shown: those with both a price rule and a pinned input schema."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from falkit.errors import FalError
from falkit.models import ModelKind, Models, UnknownEndpointError
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import NotPinnedError, require_endpoint
from falkit.schemas_input import InputSchema
from falkit.text import quoted

LOG = logging.getLogger(__name__)


class SchemaSource(Protocol):
    """Where pinned input schemas come from: `PinnedSchemas`, or anything that answers like it."""

    def endpoints(self) -> tuple[str, ...]: ...

    def input_schema(self, endpoint: str) -> InputSchema: ...


@dataclass(frozen=True)
class Described:
    """What is known of an endpoint: the kind of request it takes and its pinned input schema."""

    kind: ModelKind
    schema: InputSchema


class SchemaCatalog:
    """Endpoints with a price rule (which gives their kind) and a pinned schema, side by side."""

    def __init__(self, kinds: Mapping[str, ModelKind], schemas: SchemaSource) -> None:
        self._kinds = dict(kinds)
        self._schemas = schemas

    def endpoints(self) -> tuple[str, ...]:
        """The endpoints that have both a price rule and a pinned schema, sorted."""
        return tuple(sorted(set(self._kinds) & set(self._schemas.endpoints())))

    def describe(self, endpoint: str) -> Described:
        """The kind and the input schema of an endpoint; one that lacks either is refused."""
        require_endpoint(endpoint)
        kind = self._kinds.get(endpoint)
        pinned = endpoint in self._schemas.endpoints()
        if kind is None or not pinned:
            raise self._refusal(endpoint, priced=kind is not None, pinned=pinned)
        return Described(kind, self._schemas.input_schema(endpoint))

    def _refusal(self, endpoint: str, *, priced: bool, pinned: bool) -> FalError:
        lacking = [
            what
            for what, present in (("pinned schema", pinned), ("price rule", priced))
            if not present
        ]
        LOG.info("%s cannot be shown, it has no %s", endpoint, " and no ".join(lacking))
        message = (
            f"{quoted(endpoint)} has no {' and no '.join(lacking)}; "
            f"the endpoints that have both are {', '.join(self.endpoints()) or 'none'}"
        )
        return UnknownEndpointError(message) if pinned else NotPinnedError(message)


def load_catalog() -> SchemaCatalog:
    """The catalog of the data the plugin ships: its price rules and its pinned schemas."""
    models = Models.load()
    kinds = {endpoint: models.model_for(endpoint).kind for endpoint in models.endpoints()}
    return SchemaCatalog(kinds, PinnedSchemas())
