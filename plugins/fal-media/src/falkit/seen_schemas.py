"""Input schemas as get_model_schema answered them, read out of the answers the Post hook saved.
UNTESTED against a real MCP answer: fal's page names the tool and no field of its reply.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from falkit.clock import Today
from falkit.schemas import read_input
from falkit.schemas_index import SchemaDataError
from falkit.schemas_input import InputSchema
from falkit.schemas_refs import Dereferencer
from falkit.seen_store import SCHEMA_TOOL, Saved, SeenStore
from falkit.text import clipped

LOG = logging.getLogger(__name__)

# Where an answer that is no OpenAPI document may keep the input schema beside the output one.
WRAPPER_KEYS = ("input_schema", "inputSchema", "input")
MAX_KEYS_SHOWN = 8
_KEY_CHARS = 30
_NOTE_CHARS = 120


class NoSavedSchemaError(SchemaDataError):
    """No saved answer of the endpoint holds an input schema that can be read."""


@dataclass(frozen=True)
class SavedSchema:
    """The newest readable input schema that fal sent for an endpoint, with its file."""

    schema: InputSchema
    name: str

    @property
    def day(self) -> date:
        return self.schema.fetched_on


def _keys_of(body: Mapping[str, object]) -> str:
    shown = [clipped(str(key), _KEY_CHARS) for key in list(body)[:MAX_KEYS_SHOWN]]
    more = ", ..." if len(body) > MAX_KEYS_SHOWN else ""
    return (", ".join(shown) or "none") + more


def _object_schema(document: Mapping[str, object], node: object, where: str) -> dict[str, object]:
    """The node with its local $refs inlined from the document; it must list properties."""
    inlined = Dereferencer(document).resolve(node)
    if not isinstance(inlined, dict) or not isinstance(inlined.get("properties"), Mapping):
        raise SchemaDataError(f"{where} has no properties")
    return inlined


def read_saved_input(endpoint: str, body: object) -> dict[str, object]:
    """The input schema in a saved answer; a shape that is not one of the three known raises."""
    if not isinstance(body, Mapping):
        raise SchemaDataError("the answer is not a JSON object")
    if "openapi" in body or "paths" in body:
        return read_input(endpoint, body)
    for key in WRAPPER_KEYS:
        if key in body:
            return _object_schema(body, body[key], f"the {key} of the answer")
    if "properties" in body:
        return _object_schema(body, body, "the answer")
    raise SchemaDataError(
        f"no input schema is recognised in the answer; its keys are {_keys_of(body)}"
    )


def _input_of(saved: Saved) -> dict[str, object]:
    if saved.body is None:
        note = clipped(saved.note, _NOTE_CHARS) or "no reason was given"
        raise SchemaDataError(f"the answer was kept as text, not as a body: {note}")
    return read_saved_input(saved.endpoint, saved.body)


def _nothing_usable(endpoint: str, reasons: list[str]) -> str:
    if not reasons:
        return f"no saved answer for {endpoint} can be read"
    if len(reasons) == 1:
        return f"the saved answer for {endpoint} has no input schema that can be read: {reasons[0]}"
    return (
        f"none of the {len(reasons)} saved answers for {endpoint} holds an input schema that "
        f"can be read; the newest: {reasons[0]}"
    )


class SavedSchemas:
    """Reads the schema answers that the Post hook saved; the newest readable one wins."""

    def __init__(self, store: SeenStore, today: Today = date.today) -> None:
        self._store = store
        self._today = today

    @classmethod
    def at_default_home(cls) -> SavedSchemas:
        return cls(SeenStore.at_default_home())

    def endpoints(self) -> tuple[str, ...]:
        """The endpoints that have any saved schema answer, sorted."""
        return self._store.endpoints(SCHEMA_TOOL)

    def latest(self, endpoint: str) -> SavedSchema:
        """The schema fal last sent for the endpoint; raises when no saved answer has one."""
        reasons: list[str] = []
        for saved in self._store.answers(SCHEMA_TOOL, endpoint):
            try:
                node = _input_of(saved)
            except SchemaDataError as error:
                LOG.info("the saved answer %s holds no usable schema: %s", saved.name, error)
                reasons.append(str(error))
                continue
            age = (self._today() - saved.day).days
            return SavedSchema(InputSchema(endpoint, saved.day, age, node), saved.name)
        raise NoSavedSchemaError(_nothing_usable(endpoint, reasons))
