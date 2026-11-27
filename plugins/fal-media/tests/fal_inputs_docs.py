"""Builders shared by the tests of the input check: toy schemas, the shipped ones, the keywords."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import date
from functools import cache
from typing import Any, cast

import pytest
from falkit.config import SCHEMAS_DIR
from falkit.inputs import check_input
from falkit.inputs_catalog import SchemaCatalog
from falkit.inputs_limits import LIMITS
from falkit.inputs_values import type_matches
from falkit.models import Models
from falkit.schemas import PinnedSchemas
from falkit.schemas_input import InputSchema, Node, as_list, leaves, type_names
from falkit.validate import is_number

DAY = date(2026, 10, 24)
ENDPOINT = "vendor/model"
Json = dict[str, Any]

SHIPPED = PinnedSchemas(SCHEMAS_DIR, today=lambda: DAY)
PRICED = Models.load().endpoints()


WIDTH = {"type": "integer", "exclusiveMinimum": 0, "maximum": 14142, "default": 512}
PIECE = {
    "type": "object",
    "properties": {"duration_ms": {"type": "integer", "minimum": 3000, "maximum": 120000}},
}

# Shaped like the real documents: a nullable field is an anyOf with null, its default beside it.
INPUT: dict[str, object] = {
    "type": "object",
    "required": ["prompt", "inputs"],
    "properties": {
        "prompt": {"type": "string", "minLength": 3, "maxLength": 50000},
        "resolution": {"type": "string", "enum": ["1K", "2K", "4K"], "default": "1K"},
        "aspect_ratio": {
            "anyOf": [{"type": "string", "enum": ["auto", "16:9"]}, {"type": "null"}],
            "default": "auto",
        },
        "thinking_level": {"anyOf": [{"type": "string", "const": "high"}, {"type": "null"}]},
        "num_images": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
        "music_length_ms": {
            "anyOf": [{"type": "integer", "minimum": 3000, "maximum": 600000}, {"type": "null"}]
        },
        "image_size": {
            "anyOf": [
                {"type": "object", "properties": {"width": WIDTH, "height": WIDTH}},
                {"type": "string", "enum": ["square", "auto"]},
            ],
            "default": "landscape_4_3",
        },
        "image_urls": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
        "inputs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "voice": {"type": "string"}},
            },
        },
        "composition_plan": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "sections": {"type": "array", "items": PIECE},
                        "chunks": {"type": "array", "items": {"oneOf": [PIECE, {"type": "null"}]}},
                    },
                },
                {"type": "null"},
            ]
        },
        "seed": {"anyOf": [{"type": "integer"}, {"type": "null"}], "default": None},
    },
}


def schema_of(node: Mapping[str, object] = INPUT, age_days: int = 3) -> InputSchema:
    return InputSchema(ENDPOINT, DAY, age_days, node)


def toy(
    properties: Mapping[str, object] | None = None,
    required: Sequence[str] = (),
    **top: object,
) -> InputSchema:
    """An input schema of the given fields, for a test that needs no real endpoint."""
    node: dict[str, object] = {"type": "object", "properties": dict(properties or {})}
    if required:
        node["required"] = list(required)
    return InputSchema(ENDPOINT, DAY, 0, {**node, **top})


def toy_for(endpoint: str, age_days: int = 0) -> InputSchema:
    """A schema of one text field, for a test that needs several endpoints side by side."""
    node = {"type": "object", "properties": {"prompt": {"type": "string"}}}
    return InputSchema(endpoint, DAY, age_days, node)


class MemorySource:
    """Pinned schemas held in memory; it answers like `PinnedSchemas` and notes what was read."""

    def __init__(self, schemas: Iterable[InputSchema]) -> None:
        self._schemas = {schema.endpoint: schema for schema in schemas}
        self.read: list[str] = []

    def endpoints(self) -> tuple[str, ...]:
        return tuple(sorted(self._schemas))

    def input_schema(self, endpoint: str) -> InputSchema:
        self.read.append(endpoint)
        return self._schemas[endpoint]


def shipped_catalog(today: Callable[[], date] = lambda: DAY) -> SchemaCatalog:
    """The catalog of the shipped data, with the day its pins are counted from fixed."""
    models = Models.load()
    kinds = {endpoint: models.model_for(endpoint).kind for endpoint in models.endpoints()}
    return SchemaCatalog(kinds, PinnedSchemas(SCHEMAS_DIR, today=today))


def field(shape: Mapping[str, object]) -> InputSchema:
    """A schema with the one field `x` of the given shape."""
    return toy({"x": shape})


def lines(schema: InputSchema, payload: Mapping[str, object]) -> list[str]:
    """What the check says about a payload, one `path message` line per problem."""
    return [str(problem) for problem in check_input(schema, payload)]


def lines_for(shape: Mapping[str, object], value: object) -> list[str]:
    """What the check says about one value held by the field `x` of the given shape."""
    return lines(field(shape), {"x": value})


@cache
def shipped_schema(endpoint: str) -> InputSchema:
    return SHIPPED.input_schema(endpoint)


FIELDS = [(endpoint, name) for endpoint in PRICED for name in shipped_schema(endpoint).properties]
LISTED = [row for row in FIELDS if shipped_schema(row[0]).values(row[1])]
LIMITED = [
    (endpoint, path, limit.keyword, bound)
    for endpoint in PRICED
    for path in shipped_schema(endpoint).paths()
    for limit in LIMITS
    for bound in sorted(set(shipped_schema(endpoint).limits(path, limit.keyword)))
]


def params(rows: Iterable[tuple[object, ...]]) -> list[object]:
    """Cases for parametrize, each named by its values so that a failure says which it was."""
    return [pytest.param(*row, id="::".join(str(part) for part in row)) for row in rows]


def owned_shapes(node: Node, owner: str | None = None) -> Iterator[tuple[str | None, Node]]:
    """Every shape inside a schema with the name of the field that holds it."""
    yield owner, node
    properties = node.get("properties")
    fields = list(properties.items()) if isinstance(properties, Mapping) else []
    inner = [(owner, node.get("items")), (owner, node.get("additionalProperties"))]
    choices = [
        (owner, child) for child in [*as_list(node.get("anyOf")), *as_list(node.get("oneOf"))]
    ]
    for name, child in [*fields, *inner, *choices]:
        if isinstance(child, Mapping):
            yield from owned_shapes(child, name)


def schema_nodes(node: Node) -> Iterator[Node]:
    """Every shape inside a schema: its fields, items, choices and extra members."""
    return (shape for _, shape in owned_shapes(node))


def _at_least(bound: object, default: int) -> int:
    return max(math.ceil(bound), 1) if is_number(bound) else default


def _least(shape: Node, default: int) -> int:
    """The smallest whole number the shape's lower bound allows, or the default without one."""
    low, above = shape.get("minimum"), shape.get("exclusiveMinimum")
    if is_number(low):
        return math.ceil(low)
    return math.floor(above) + 1 if is_number(above) else default


def _array(shape: Node) -> list[object]:
    items = shape.get("items")
    count = _at_least(shape.get("minItems"), 1)
    return [sample(items) if isinstance(items, Mapping) else "x" for _ in range(count)]


def _object(shape: Node) -> dict[str, object]:
    properties = shape.get("properties")
    required = as_list(shape.get("required"))
    if not isinstance(properties, Mapping):
        return {}
    return {name: sample(child) for name, child in properties.items() if name in required}


PLAIN: Mapping[str, Callable[[Node], object]] = {
    "string": lambda shape: "x" * _at_least(shape.get("minLength"), 1),
    "integer": lambda shape: _least(shape, 1),
    "number": lambda shape: _least(shape, 1),
    "boolean": lambda shape: True,
    "null": lambda shape: None,
    "array": _array,
    "object": _object,
}


def sample(shape: Node) -> object:
    """A value the shape takes: the first it lists, else the plainest value of its first type."""
    options = leaves(shape)
    leaf = next((option for option in options if "null" not in type_names(option)), options[0])
    listed = [*as_list(leaf.get("enum")), *([leaf["const"]] if "const" in leaf else [])]
    if listed:
        return listed[0]
    return PLAIN[next(iter(type_names(leaf)), "string")](leaf)


def member_shape(shape: Node, name: str) -> Node:
    """The shape of the field of that name, found in the shape or in a choice inside it."""
    properties = _holder(shape, name)["properties"]
    assert isinstance(properties, Mapping)
    member = properties[name]
    assert isinstance(member, Mapping)
    return member


def required_payload(schema: InputSchema) -> dict[str, object]:
    """A payload of the required fields only, each with a plain value its shape takes."""
    return {name: sample(member_shape(schema.schema, name)) for name in schema.required}


def nest(path: str, value: object) -> dict[str, object]:
    """`a.b` and 1 make {"a": {"b": 1}}: a payload with the value at a dotted field path."""
    head, _, tail = path.partition(".")
    return {head: nest(tail, value) if tail else value}


def problem_path(path: str) -> str:
    """Where the check reports the field at a schema path: `a.b[].c` is `input/a/b[0]/c`."""
    return "input/" + path.replace(".", "/").replace("[]", "[0]")


def _holder(shape: Node, name: str) -> Node:
    """The first shape inside this one, choices included, that has a field of that name."""
    for leaf in leaves(shape):
        properties = leaf.get("properties")
        if isinstance(properties, Mapping) and name in properties:
            return leaf
    raise LookupError(f"no shape has a field {name!r}")


def _item_shape(shape: Node) -> Node:
    for leaf in leaves(shape):
        items = leaf.get("items")
        if isinstance(items, Mapping):
            return items
    raise LookupError("no array inside the shape")


def with_value(shape: Node, path: str, value: object) -> object:
    """A sample of the shape with the value put in at the path (`a.b[].c`), the rest plain."""
    if not path:
        return value
    head, _, tail = path.partition(".")
    name = head.removesuffix("[]")
    member = member_shape(shape, name)
    built = _object(_holder(shape, name))
    if head.endswith("[]"):
        built[name] = [with_value(_item_shape(member), tail, value)]
    else:
        built[name] = with_value(member, tail, value)
    return built


def paired(schema: InputSchema, payload: Mapping[str, object]) -> dict[str, object]:
    """The payload with a plain value for each field that a set field is only taken with."""
    partners = {schema.needs(name) for name in payload if name in schema.properties}
    added = {
        name: sample(member_shape(schema.schema, name))
        for name in partners
        if name is not None and name not in payload
    }
    return {**payload, **added}


def payload_with(schema: InputSchema, path: str, value: object) -> dict[str, object]:
    """A payload that is plain but for the value held at the path of a field."""
    built = with_value(schema.schema, path, value)
    assert isinstance(built, dict)
    return paired(schema, built)


def _text(size: int) -> object:
    return "x" * size


def _list(size: int) -> object:
    return [{}] * size


# For each keyword on a size: how to make a value of that size, and the step that goes past it.
SIZED: Mapping[str, tuple[Callable[[int], object], int]] = {
    "minLength": (_text, -1),
    "maxLength": (_text, 1),
    "minItems": (_list, -1),
    "maxItems": (_list, 1),
}
# For each keyword on a number: the value that meets the limit and the value just past it.
NUMBERS: Mapping[str, Callable[[float], tuple[float, float]]] = {
    "minimum": lambda bound: (bound, bound - 1),
    "maximum": lambda bound: (bound, bound + 1),
    "exclusiveMinimum": lambda bound: (bound + 1, bound),
    "exclusiveMaximum": lambda bound: (bound - 1, bound),
}


def limit_values(keyword: str, bound: float) -> tuple[object, object]:
    """A value that meets the limit and one just past it, in the kind the keyword is about."""
    if keyword in SIZED:
        build, step = SIZED[keyword]
        return build(int(bound)), build(int(bound) + step)
    return NUMBERS[keyword](bound)


def problems_at(schema: InputSchema, payload: Mapping[str, object], name: str) -> list[str]:
    """The lines of the check that concern one top-level field or anything inside it."""
    here = (f"input/{name}", f"input/{name}/", f"input/{name}[")
    return [
        str(problem)
        for problem in check_input(schema, payload)
        if problem.path == here[0] or problem.path.startswith(here[1:])
    ]


def wrong_value(types: Sequence[str]) -> object | None:
    """A plain value of none of the given JSON types, or None when there is no such value."""
    candidates: list[object] = [5, "x", True, [], {}]
    return next(
        (value for value in candidates if not any(type_matches(value, n) for n in types)), None
    )


def edited(schema: InputSchema, *edits: Callable[[Json], None]) -> InputSchema:
    """A copy of a pinned schema after the edits were made to a copy of its document."""
    document: Json = copy.deepcopy(dict(schema.schema))
    for edit in edits:
        edit(document)
    return InputSchema(schema.endpoint, schema.fetched_on, schema.age_days, document)


def edited_at(schema: InputSchema, path: str, edit: Callable[[Json], None]) -> InputSchema:
    """A copy of a pinned schema after the edit was made to each shape the field may take."""
    copied = edited(schema)
    for shape in copied.alternatives(path):
        edit(cast(Json, shape))
    return copied
