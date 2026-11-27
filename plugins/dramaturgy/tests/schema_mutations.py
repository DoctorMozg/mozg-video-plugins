"""Systematically broken copies of documents and schemas, to hold two validators against each other.

A validator here is `Callable[[object], bool]`, true when the document fits. Neither the module
nor the cases know which two they are, so the same copies serve any pair.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

Json = Any
Step = str | int
Place = tuple[Step, ...]
Verdict = Callable[[object], bool]

# A list of 30 shots would otherwise be mended 30 times over; the first ones show the shape.
PER_SHAPE = 1

# Keywords whose value is a schema, a map of schemas and a list of schemas.
ONE_SCHEMA = ("items", "not", "if", "then", "else", "additionalProperties")
MAP_OF_SCHEMAS = ("properties", "$defs")
LIST_OF_SCHEMAS = ("allOf", "anyOf")
# Keywords whose removal or change would leave a reference unresolved or change nothing.
SKIPPED = ("$defs", "$schema", "$id", "title", "description")
# Removing a keyword only loosens a schema; for these a validator can still go wrong doing it.
LOOSENED = ("$ref", "if", "then", "else", "additionalProperties", "items", "not", "allOf", "anyOf")
# What a keyword is turned into so that the document it used to allow is refused.
TIGHTER: dict[str, Callable[[Any], Json]] = {
    "required": lambda old: [*old, "zz_never"],
    "enum": lambda old: ["zz_never"],
    "const": lambda old: "zz_never",
    "pattern": lambda old: "^zz_never$",
    "minLength": lambda old: 10**6,
    "maxLength": lambda old: 0,
    "minimum": lambda old: 10**9,
    "maximum": lambda old: -(10**9),
    "exclusiveMinimum": lambda old: 10**9,
    "minItems": lambda old: 10**6,
    "additionalProperties": lambda old: False,
    "type": lambda old: "null",
    "not": lambda old: {},
    "anyOf": lambda old: [{"not": {}}],
    "dependentRequired": lambda old: {"id": ["zz_never"]},
}


@dataclass
class Tally:
    """What a comparison saw: how many copies, how many the first validator refused, and splits."""

    cases: int = 0
    refused: int = 0
    disagreements: list[str] = field(default_factory=list)

    def add(self, label: str, first: Verdict, second: Verdict, document: object) -> None:
        self.cases += 1
        one, other = _decided(first, document), _decided(second, document)
        if isinstance(one, Exception) or isinstance(other, Exception):
            self.disagreements.append(f"{label}: a validator raised {one!r} / {other!r}")
            return
        self.refused += not one
        if one != other:
            self.disagreements.append(
                f"{label}: the first says {'fits' if one else 'refused'}, "
                f"the second says {'fits' if other else 'refused'}"
            )


def _decided(validator: Verdict, document: object) -> bool | Exception:
    try:
        return validator(document)
    except Exception as error:
        return error


def capped(cases: list[tuple[str, Json]], limit: int | None) -> list[tuple[str, Json]]:
    """An even sample of at most `limit` cases (all of them for None), the same on every run."""
    if limit is None or len(cases) <= limit:
        return cases
    stride = len(cases) / limit
    return [cases[int(index * stride)] for index in range(limit)]


def walk(node: Json, place: Place = ()) -> Iterator[tuple[Place, Json]]:
    yield place, node
    if isinstance(node, dict):
        for key, child in node.items():
            yield from walk(child, (*place, key))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from walk(child, (*place, index))


def sampled(document: Json) -> list[tuple[Place, Json]]:
    """The nodes of a document, `PER_SHAPE` at most of each shape (a path with numbers blanked)."""
    seen: Counter[tuple[tuple[str, ...], str]] = Counter()
    kept: list[tuple[Place, Json]] = []
    for place, node in walk(document):
        shape = (
            tuple("[]" if isinstance(step, int) else step for step in place),
            type(node).__name__,
        )
        seen[shape] += 1
        if seen[shape] <= PER_SHAPE:
            kept.append((place, node))
    return kept


def replaced(document: Json, place: Place, value: Json) -> Json:
    if not place:
        return value
    copy = deepcopy(document)
    _parent(copy, place)[place[-1]] = value
    return copy


def without(document: Json, place: Place) -> Json:
    copy = deepcopy(document)
    del _parent(copy, place)[place[-1]]
    return copy


def _parent(document: Json, place: Place) -> Json:
    node = document
    for step in place[:-1]:
        node = node[step]
    return node


def variants(node: Json) -> list[tuple[str, Json]]:
    """Ways to break one value: other types, and the edges of its own type."""
    found: list[tuple[str, Json]] = [
        ("null", None),
        ("true", True),
        ("zero", 0),
        ("text", "zzz"),
        ("empty list", []),
        ("empty object", {}),
    ]
    if isinstance(node, bool):
        found.append(("flipped", not node))
    elif isinstance(node, int | float):
        found += [
            ("negated", -node),
            ("minus one", node - 1),
            ("half more", node + 0.5),
            ("as a float", float(node)),
            ("huge", 10**12),
            ("as text", str(node)),
        ]
    elif isinstance(node, str):
        found += [
            ("empty text", ""),
            ("trailing space", node + " "),
            ("upper case", node.upper()),
            ("last character dropped", node[:-1]),
            ("long", "x" * 300),
            ("accented", node + "\N{LATIN SMALL LETTER E WITH ACUTE}"),
        ]
    elif isinstance(node, list) and node:
        found += [("first item twice", [*node, node[0]]), ("last item dropped", node[:-1])]
    elif isinstance(node, dict):
        found.append(("extra member", {**node, "zz_extra": 1}))
    # A copy equal to the original, down to the type, would only be run twice.
    return [(label, new) for label, new in found if new != node or type(new) is not type(node)]


def broken_documents(document: Json) -> Iterator[tuple[str, Json]]:
    """Copies of the document with one fault each, labelled by the place and the fault."""
    for place, node in sampled(document):
        where = ".".join(str(step) for step in place) or "<document>"
        for label, value in variants(node):
            yield f"{where} {label}", replaced(document, place, value)
        if place:
            yield f"{where} removed", without(document, place)


def schema_places(schema: Json, place: Place = ()) -> Iterator[Place]:
    """The places of the schemas inside a schema, the schema itself first."""
    yield place
    if not isinstance(schema, dict):
        return
    for keyword in ONE_SCHEMA:
        if keyword in schema:
            yield from schema_places(schema[keyword], (*place, keyword))
    for keyword in MAP_OF_SCHEMAS:
        for name, child in schema.get(keyword, {}).items():
            yield from schema_places(child, (*place, keyword, name))
    for keyword in LIST_OF_SCHEMAS:
        for index, child in enumerate(schema.get(keyword, [])):
            yield from schema_places(child, (*place, keyword, index))


def broken_schemas(schema: Json) -> Iterator[tuple[str, Json]]:
    """Copies of the schema with one keyword gone, and with one made so strict nothing passes it."""
    for place in schema_places(schema):
        node = schema
        for step in place:
            node = node[step]
        if not isinstance(node, dict):
            continue
        for keyword in node:
            where = "/".join(str(step) for step in (*place, keyword)) or keyword
            if keyword in SKIPPED:
                continue
            if keyword in LOOSENED:
                yield f"{where} removed", without(schema, (*place, keyword))
            if keyword in TIGHTER:
                yield (
                    f"{where} tightened",
                    replaced(schema, (*place, keyword), TIGHTER[keyword](node[keyword])),
                )
