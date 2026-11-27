"""Schemas for the drift tests: one endpoint as the pin has it and as fal sent it later."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from fal_schema_docs import compact, openapi_document, write_pinned
from fal_seen_docs import SCHEMA
from falkit.schemas import PinnedSchemas
from falkit.schemas_input import InputSchema
from falkit.seen_store import SeenStore

TOY = "toy/endpoint"
OTHER = "toy/other"
# The day the test clock stands on, which is the day every saved answer is seen.
TODAY = date(2026, 10, 24)
PINNED_DAY = date(2026, 10, 1)

PROMPT = {"type": "string", "minLength": 1}
FIELDS: dict[str, object] = {"prompt": PROMPT, "seed": {"type": "integer"}}


def fields_of(node: Mapping[str, object]) -> tuple[str, ...]:
    """The names of the fields a schema node lists."""
    return InputSchema(TOY, TODAY, 0, node).properties


def pin(
    folder: Path, documents: Mapping[str, Mapping[str, object]], day: date = PINNED_DAY
) -> PinnedSchemas:
    """A folder of pinned documents (endpoint to its fields), read as of the test day."""
    bodies = {endpoint: compact(openapi_document(endpoint, f)) for endpoint, f in documents.items()}
    write_pinned(folder, bodies, day)
    return PinnedSchemas(folder, today=lambda: TODAY)


def save_schema(
    store: SeenStore, endpoint: str = TOY, fields: Mapping[str, object] | None = None
) -> Path:
    """Keeps a get_model_schema answer that is the queue document of the endpoint."""
    return store.save(
        SCHEMA, endpoint, openapi_document(endpoint, FIELDS if fields is None else fields)
    )
