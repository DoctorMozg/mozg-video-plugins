"""A request to start from: the generation-plan request of an endpoint with its input pre-filled."""

from __future__ import annotations

import copy
import logging
from collections.abc import Mapping

from falkit.models import KINDS
from falkit.schemas_input import InputSchema
from falkit.text import exact_json, quoted

LOG = logging.getLogger(__name__)


def _require_schema(schema: object) -> None:
    if not isinstance(schema, InputSchema):
        raise ValueError(f"schema must be an InputSchema, got {quoted(schema)}")


def input_template(schema: InputSchema) -> dict[str, object]:
    """Each field with a default set to it, each other required field null, in fal's order;
    so is a field that a default is only taken with."""
    _require_schema(schema)
    # A required name the schema never declares still needs a value, so it comes after the rest.
    names = dict.fromkeys([*schema.ordered_properties, *schema.required])
    # A default that fal takes only beside another field brings that field along as a blank.
    partners = {schema.needs(name) for name in schema.properties if schema.defaults(name)}
    found: dict[str, object] = {}
    blanks: list[str] = []
    for name in names:
        defaults = schema.defaults(name)
        if defaults:
            found[name] = copy.deepcopy(defaults[0])
        elif name in schema.required or name in partners:
            found[name] = None
            blanks.append(name)
    LOG.debug(
        "the template for %s has %d field(s) to fill in: %s", schema.endpoint, len(blanks), blanks
    )
    return found


def request_template(schema: InputSchema, kind: str) -> dict[str, object]:
    """A request of the generation-plan contract; each null in its input is a value still due."""
    _require_schema(schema)
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}, got {quoted(kind)}")
    return {
        "id": f"{kind}-1",
        "kind": kind,
        "endpoint": schema.endpoint,
        "input": input_template(schema),
    }


def template_text(template: Mapping[str, object]) -> str:
    """The template as indented JSON in the order built; unprintable characters are escaped."""
    return exact_json(template) + "\n"
