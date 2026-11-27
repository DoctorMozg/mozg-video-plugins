"""Corner cases of the contract validator, as tables a second validator can be held to as well."""

from __future__ import annotations

from typing import Any

import pytest
from _pytest.mark.structures import ParameterSet
from schema_docs import Pair

Keywords = dict[str, Any]

GRINNING_FACE = "\N{GRINNING FACE}"
E_ACUTE_APART = "e\N{COMBINING ACUTE ACCENT}"
ARABIC_THREE = "\N{ARABIC-INDIC DIGIT THREE}"

ID = {"$defs": {"id": {"type": "string"}}}
NODE = {
    "$defs": {
        "node": {
            "properties": {"n": {"type": "integer"}, "next": {"$ref": "#/$defs/node"}},
        }
    },
    "$ref": "#/$defs/node",
}


def case(keywords: Keywords, instance: object, expected: list[Pair], why: str) -> ParameterSet:
    return pytest.param(keywords, instance, expected, id=why)


def chain(depth: int, last: object) -> dict[str, object]:
    """A linked list `depth` nodes long whose last node holds `last` as its number."""
    node: dict[str, object] = {"n": last}
    for _ in range(depth - 1):
        node = {"n": 1, "next": node}
    return node


TYPES = [
    case({"type": "integer"}, True, [("", "type")], "true is not an integer"),
    case({"type": "number"}, True, [("", "type")], "true is not a number"),
    case({"type": "number"}, False, [("", "type")], "false is not a number"),
    case({"type": "integer"}, 1.0, [], "1.0 is an integer"),
    case({"type": "integer"}, 1.5, [("", "type")], "1.5 is not an integer"),
    case({"type": "boolean"}, 1, [("", "type")], "1 is not a boolean"),
    case({"type": ["string", "null"]}, None, [], "null where null is allowed"),
    case({"type": ["string", "null"]}, 5, [("", "type")], "a number where text or null is wanted"),
    case({"type": "object"}, [], [("", "type")], "a list is not an object"),
    case({"type": "array"}, {}, [("", "type")], "an object is not an array"),
    case({"type": "string"}, None, [("", "type")], "null is not a string"),
]

EQUALITY = [
    case({"enum": [1, 2]}, True, [("", "enum")], "enum: true is not 1"),
    case({"enum": [0, 1]}, False, [("", "enum")], "enum: false is not 0"),
    case({"enum": [1]}, 1.0, [], "enum: 1.0 is 1"),
    case({"enum": [True]}, 1, [("", "enum")], "enum: 1 is not true"),
    case({"enum": [[1]]}, [True], [("", "enum")], "enum: a true inside a list is not 1"),
    case({"enum": ["a", "b"]}, "b", [], "enum: a listed text"),
    case({"enum": ["a", "b"]}, "c", [("", "enum")], "enum: an unlisted text"),
    case({"const": 1}, True, [("", "const")], "const: true is not 1"),
    case({"const": 0}, False, [("", "const")], "const: false is not 0"),
    case({"const": None}, None, [], "const: null is null"),
    case({"const": None}, 0, [("", "const")], "const: 0 is not null"),
    case({"const": False}, None, [("", "const")], "const: null is not false"),
    case({"const": {"a": [1]}}, {"a": [1.0]}, [], "const: 1.0 deep inside is 1"),
    case({"const": {"a": [1]}}, {"a": [True]}, [("", "const")], "const: true deep inside is not 1"),
]

STRINGS = [
    case({"minLength": 2}, "a", [("", "minLength")], "minLength: one short"),
    case({"minLength": 2}, "ab", [], "minLength: exactly long enough"),
    case(
        {"minLength": 2}, GRINNING_FACE, [("", "minLength")], "minLength: a code point, not UTF-16"
    ),
    case({"maxLength": 1}, GRINNING_FACE, [], "maxLength: one code point beyond the BMP is one"),
    case(
        {"maxLength": 1},
        E_ACUTE_APART,
        [("", "maxLength")],
        "maxLength: a base and an accent are two",
    ),
    case({"maxLength": 3}, "abcd", [("", "maxLength")], "maxLength: one over"),
    case({"minLength": 5}, 12, [], "minLength says nothing of a number"),
    case({"pattern": "[0-9]+"}, "ab 12 cd", [], "pattern: found inside, as a search"),
    case({"pattern": "^[0-9]+$"}, "ab 12", [("", "pattern")], "pattern: anchors pin the text"),
    case({"pattern": r"^\d+$"}, ARABIC_THREE, [("", "pattern")], "pattern: \\d is ASCII"),
    case(
        {"pattern": "^[0-9a-f]{4}$"},
        "abcd\n",
        [("", "pattern")],
        "pattern: $ is not before a newline",
    ),
    case({"pattern": "^a"}, 5, [], "pattern says nothing of a number"),
]

NUMBERS = [
    case({"minimum": 1}, 0, [("", "minimum")], "minimum: below"),
    case({"minimum": 1}, 1, [], "minimum: equal"),
    case({"minimum": 1}, 1.0, [], "minimum: equal as a float"),
    case({"minimum": 2}, True, [], "minimum says nothing of true"),
    case({"maximum": 0}, True, [], "maximum says nothing of true"),
    case({"exclusiveMinimum": 1}, True, [], "exclusiveMinimum says nothing of true"),
    case({"minimum": 1}, "0", [], "minimum says nothing of text"),
    case({"minimum": 2**53 + 1}, float(2**53), [("", "minimum")], "minimum: compared exactly"),
    case({"maximum": 3}, 3, [], "maximum: equal"),
    case({"maximum": 3}, 3.5, [("", "maximum")], "maximum: above"),
    case({"exclusiveMinimum": 0}, 0, [("", "exclusiveMinimum")], "exclusiveMinimum: equal"),
    case({"exclusiveMinimum": 0}, 0.001, [], "exclusiveMinimum: just above"),
    case({"exclusiveMinimum": 0}, -1, [("", "exclusiveMinimum")], "exclusiveMinimum: below"),
]

ARRAYS = [
    case({"minItems": 1}, [], [("", "minItems")], "minItems: empty"),
    case({"minItems": 1}, [0], [], "minItems: one is enough"),
    case({"minItems": 1}, "", [], "minItems says nothing of text"),
    case(
        {"items": {"type": "integer"}},
        [1, "a", 2.5, 3],
        [("[1]", "type"), ("[2]", "type")],
        "items: each faulty item is named by its place",
    ),
    case({"uniqueItems": True}, [1, True], [], "uniqueItems: 1 and true differ"),
    case({"uniqueItems": True}, [0, False], [], "uniqueItems: 0 and false differ"),
    case(
        {"uniqueItems": True}, [1, 1.0], [("[1]", "uniqueItems")], "uniqueItems: 1 and 1.0 repeat"
    ),
    case({"uniqueItems": True}, [[1], [True]], [], "uniqueItems: lists of 1 and of true differ"),
    case(
        {"uniqueItems": True},
        [{"a": 1}, {"a": 1.0}],
        [("[1]", "uniqueItems")],
        "uniqueItems: objects of 1 and of 1.0 repeat",
    ),
    case(
        {"uniqueItems": True},
        [{"a": 1, "b": 2}, {"b": 2, "a": 1}],
        [("[1]", "uniqueItems")],
        "uniqueItems: key order does not matter",
    ),
    case(
        {"uniqueItems": True},
        ["a", "a", "a"],
        [("[1]", "uniqueItems"), ("[2]", "uniqueItems")],
        "uniqueItems: every repeat is named",
    ),
    case({"uniqueItems": False}, [1, 1], [], "uniqueItems false allows repeats"),
]

OBJECTS = [
    case(
        {"required": ["a", "b"]},
        {},
        [("a", "required"), ("b", "required")],
        "required: each missing member is named at its own place",
    ),
    case({"required": ["a"]}, {"a": None}, [], "required: a null member is present"),
    case({"required": ["a"]}, [], [], "required says nothing of a list"),
    case({"minProperties": 1}, {}, [("", "minProperties")], "minProperties: empty"),
    case({"minProperties": 1}, {"a": None}, [], "minProperties: one member is enough"),
    case({"minProperties": 1}, [], [], "minProperties says nothing of a list"),
    case(
        {"properties": {"x": {"required": ["y"]}}},
        {"x": {}},
        [("x.y", "required")],
        "required: the place is nested",
    ),
    case(
        {"properties": {"a": {"type": "integer"}}},
        {"a": "s"},
        [("a", "type")],
        "properties: a faulty member",
    ),
    case(
        {"properties": {"a": {"type": "integer"}}}, {}, [], "properties: an absent member is fine"
    ),
    case(
        {"properties": {"a": {}}, "additionalProperties": False},
        {"a": 1, "b": 2},
        [("b", "additionalProperties")],
        "additionalProperties false: an unknown member",
    ),
    case(
        {"properties": {"a": {}}, "additionalProperties": {"type": "integer"}},
        {"a": "x", "b": "y"},
        [("b", "type")],
        "additionalProperties as a schema: only the unknown members are held to it",
    ),
    case(
        {"properties": {"a": {}}, "additionalProperties": True},
        {"a": 1, "b": 2},
        [],
        "additionalProperties true allows more",
    ),
    case(
        {"dependentRequired": {"a": ["b", "c"]}},
        {"a": 1},
        [("b", "dependentRequired"), ("c", "dependentRequired")],
        "dependentRequired: both followers are named",
    ),
    case({"dependentRequired": {"a": ["b"]}}, {}, [], "dependentRequired: no trigger, no demand"),
    case({"dependentRequired": {"a": ["b"]}}, {"a": 1, "b": 2}, [], "dependentRequired: met"),
]

COMBINING = [
    case(
        {"allOf": [{"type": "string"}, {"minLength": 3}, {"pattern": "^a"}]},
        "bc",
        [("", "minLength"), ("", "pattern")],
        "allOf: every failing part reports",
    ),
    case(
        {"anyOf": [{"type": "string"}, {"type": "integer"}]}, 1, [], "anyOf: one alternative holds"
    ),
    case(
        {"anyOf": [{"type": "string"}, {"type": "integer"}]},
        None,
        [("", "anyOf")],
        "anyOf: none holds",
    ),
    case({"not": {"type": "string"}}, "x", [("", "not")], "not: the forbidden schema holds"),
    case({"not": {"type": "string"}}, 1, [], "not: the forbidden schema does not hold"),
    case(
        {
            "if": {"properties": {"kind": {"const": "a"}}, "required": ["kind"]},
            "then": {"required": ["x"]},
            "else": {"required": ["y"]},
        },
        {"kind": "a"},
        [("x", "required")],
        "if: the test holds, so then applies",
    ),
    case(
        {
            "if": {"properties": {"kind": {"const": "a"}}, "required": ["kind"]},
            "then": {"required": ["x"]},
            "else": {"required": ["y"]},
        },
        {"kind": "b"},
        [("y", "required")],
        "if: the test fails, so else applies",
    ),
    case({"then": {"required": ["x"]}}, {}, [], "then without if does nothing"),
    case({"else": {"required": ["x"]}}, {}, [], "else without if does nothing"),
    case({"properties": {"a": False}}, {"a": 1}, [("a", "false")], "the schema false refuses all"),
    case({"properties": {"a": True}}, {"a": 1}, [], "the schema true allows all"),
]

PLACES = [
    case(
        {"properties": {"a b": {"type": "integer"}}},
        {"a b": "x"},
        [('["a b"]', "type")],
        "a member name with a space is quoted",
    ),
    case(
        {
            "properties": {
                "a": {"properties": {"b": {"items": {"properties": {"c": {"type": "integer"}}}}}}
            }
        },
        {"a": {"b": [{"c": 1}, {"c": "x"}]}},
        [("a.b[1].c", "type")],
        "members and items nest into one path",
    ),
    case(
        {"properties": {"items": {"items": {"type": "integer"}}}},
        {"items": [1, "x"]},
        [("items[1]", "type")],
        "a member called items is not the keyword",
    ),
]

REFERENCES = [
    case(
        {**ID, "properties": {"a": {"$ref": "#/$defs/id", "maxLength": 2}}},
        {"a": "abc"},
        [("a", "maxLength")],
        "a reference and its sibling keyword both apply",
    ),
    case(
        {**ID, "properties": {"a": {"$ref": "#/$defs/id", "maxLength": 2}}},
        {"a": 1},
        [("a", "type")],
        "the referenced type fails and the sibling says nothing of a number",
    ),
    case(NODE, chain(40, 1), [], "a recursive reference ends on a finite instance"),
    case(
        NODE,
        chain(40, "x"),
        [("next." * 39 + "n", "type")],
        "a recursive reference reports the fault at the bottom",
    ),
]

ALL_CASES = [
    *TYPES,
    *EQUALITY,
    *STRINGS,
    *NUMBERS,
    *ARRAYS,
    *OBJECTS,
    *COMBINING,
    *PLACES,
    *REFERENCES,
]

# Where `jsonschema` matches patterns with Python's `re`, which JSON Schema does not ask for.
DEVIATING_IDS = frozenset({"pattern: \\d is ASCII", "pattern: $ is not before a newline"})
AGREED = [each for each in ALL_CASES if each.id not in DEVIATING_IDS]
DEVIATING = [each for each in ALL_CASES if each.id in DEVIATING_IDS]
