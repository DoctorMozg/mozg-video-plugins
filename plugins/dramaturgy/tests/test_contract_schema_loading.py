"""Loading a contract schema: what is refused so that nothing is read in silence, and from where."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from dramakit.contract_schema import (
    BUNDLED_DIR,
    DIALECT,
    SUPPORTED_KEYWORDS,
    ContractSchema,
    SchemaError,
    bundled_contract,
)
from schema_docs import small_schema

Keywords = dict[str, Any]

# The keywords the four contracts use, as the reviewer fixed them for the validator (2026-10-25).
DECIDED = frozenset(
    {
        "$schema",
        "$id",
        "$defs",
        "$ref",
        "title",
        "description",
        "type",
        "enum",
        "const",
        "properties",
        "required",
        "additionalProperties",
        "minProperties",
        "items",
        "minItems",
        "uniqueItems",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "allOf",
        "anyOf",
        "not",
        "if",
        "then",
        "else",
        "dependentRequired",
    }
)

UNREAD_KEYWORDS = [
    "format",
    "oneOf",
    "patternProperties",
    "contains",
    "prefixItems",
    "propertyNames",
    "unevaluatedProperties",
    "unevaluatedItems",
    "dependentSchemas",
    "multipleOf",
    "exclusiveMaximum",
    "maxItems",
    "maxProperties",
    "minContains",
    "default",
    "examples",
    "deprecated",
    "readOnly",
    "contentEncoding",
    "$comment",
    "$anchor",
    "$dynamicRef",
    "$vocabulary",
    "definitions",
    "dependencies",
]

# Each shape puts the unread keyword `format` somewhere other than the top of the schema.
HIDING_PLACES = [
    pytest.param({"properties": {"a": {"format": "x"}}}, "#/properties/a/format", id="property"),
    pytest.param({"$defs": {"a": {"format": "x"}}}, "#/$defs/a/format", id="definition"),
    pytest.param({"items": {"format": "x"}}, "#/items/format", id="items"),
    pytest.param({"allOf": [{}, {"format": "x"}]}, "#/allOf/1/format", id="allOf"),
    pytest.param({"anyOf": [{"format": "x"}]}, "#/anyOf/0/format", id="anyOf"),
    pytest.param({"not": {"format": "x"}}, "#/not/format", id="not"),
    pytest.param({"if": {"format": "x"}}, "#/if/format", id="if"),
    pytest.param({"if": {}, "then": {"format": "x"}}, "#/then/format", id="then"),
    pytest.param({"if": {}, "else": {"format": "x"}}, "#/else/format", id="else"),
    pytest.param({"then": {"format": "x"}}, "#/then/format", id="then without an if"),
    pytest.param(
        {"additionalProperties": {"format": "x"}}, "#/additionalProperties/format", id="extras"
    ),
    pytest.param({"properties": {"a/b": {"format": "x"}}}, "#/properties/a~1b/format", id="slash"),
]

MALFORMED = [
    pytest.param({"type": "float"}, "#/type must name types", id="type: an unknown name"),
    pytest.param({"type": []}, "#/type must name types", id="type: no names"),
    pytest.param({"type": ["string", "string"]}, "none twice", id="type: a name twice"),
    pytest.param({"required": "a"}, "#/required must be a list of texts", id="required: text"),
    pytest.param({"required": ["a", "a"]}, "none twice", id="required: a name twice"),
    pytest.param({"required": [1]}, "must be a list of texts", id="required: a number"),
    pytest.param({"minLength": -1}, "#/minLength must be a whole number", id="minLength: negative"),
    pytest.param({"minLength": True}, "#/minLength must be a whole number", id="minLength: true"),
    pytest.param({"minItems": 1.5}, "#/minItems must be a whole number", id="minItems: a fraction"),
    pytest.param({"maxLength": "3"}, "#/maxLength must be a whole number", id="maxLength: text"),
    pytest.param({"minimum": "1"}, "#/minimum must be a number", id="minimum: text"),
    pytest.param({"minimum": True}, "#/minimum must be a number", id="minimum: true"),
    pytest.param({"exclusiveMinimum": None}, "must be a number", id="exclusiveMinimum: null"),
    pytest.param({"pattern": "("}, "cannot be read", id="pattern: unbalanced"),
    pytest.param({"pattern": "(?i)x"}, "cannot be read", id="pattern: inline flags"),
    pytest.param({"pattern": 5}, "#/pattern must be text", id="pattern: a number"),
    pytest.param({"items": [{"type": "string"}]}, "must be one schema", id="items: a list"),
    pytest.param({"properties": []}, "#/properties must be an object", id="properties: a list"),
    pytest.param(
        {"properties": {"a": 5}}, "#/properties/a must be an object, or true or false", id="a: 5"
    ),
    pytest.param({"allOf": []}, "must list at least one schema", id="allOf: empty"),
    pytest.param({"anyOf": "x"}, "#/anyOf must be a list", id="anyOf: text"),
    pytest.param({"uniqueItems": "yes"}, "must be true or false", id="uniqueItems: text"),
    pytest.param({"enum": "ab"}, "#/enum must be a list", id="enum: text"),
    pytest.param({"title": 5}, "#/title must be text", id="title: a number"),
    pytest.param({"description": ["x"]}, "#/description must be text", id="description: a list"),
    pytest.param(
        {"additionalProperties": "no"}, "must be an object, or true or false", id="extras"
    ),
    pytest.param({"dependentRequired": {"a": "b"}}, "must be a list of texts", id="dependent"),
    pytest.param({"dependentRequired": []}, "#/dependentRequired must be an object", id="list"),
    pytest.param({"$id": 5}, "#/$id must be text", id="$id: a number"),
    pytest.param({"$defs": []}, "#/$defs must be an object", id="$defs: a list"),
    pytest.param({"$ref": 5}, "#/$ref must be text", id="$ref: a number"),
]

BAD_REFERENCES = [
    pytest.param("#/properties/x", id="into the properties"),
    pytest.param("other.json#/$defs/x", id="another file"),
    pytest.param("#", id="the whole schema"),
    pytest.param("#/$defs/a/b", id="below a definition"),
    pytest.param("https://example.org/x.json", id="a URL"),
    pytest.param("", id="nothing"),
]

SUBSCHEMA_ONLY_AT_THE_TOP = [
    pytest.param({"properties": {"a": {"$id": "x"}}}, id="$id"),
    pytest.param({"properties": {"a": {"$defs": {}}}}, id="$defs"),
    pytest.param({"properties": {"a": {"$schema": DIALECT}}}, id="$schema"),
]

IDLE_LOOPS = [
    pytest.param(
        {"$defs": {"a": {"$ref": "#/$defs/a"}}}, "#/$defs/a -> #/$defs/a", id="a refers to itself"
    ),
    pytest.param(
        {
            "$defs": {
                "a": {"allOf": [{"$ref": "#/$defs/b"}]},
                "b": {"anyOf": [{"$ref": "#/$defs/a"}]},
            }
        },
        "#/$defs/a -> #/$defs/b -> #/$defs/a",
        id="two definitions through allOf and anyOf",
    ),
    pytest.param(
        {"$defs": {"a": {"not": {"$ref": "#/$defs/a"}}}}, "#/$defs/a -> #/$defs/a", id="not"
    ),
    pytest.param(
        {"$defs": {"a": {"if": {"$ref": "#/$defs/a"}}}}, "#/$defs/a -> #/$defs/a", id="if"
    ),
    pytest.param(
        {"$defs": {"a": {"if": {}, "then": {"$ref": "#/$defs/a"}}}},
        "#/$defs/a -> #/$defs/a",
        id="then",
    ),
    pytest.param(
        {"$defs": {"a": {"$ref": "#/$defs/a"}}, "$ref": "#/$defs/a"},
        "#/$defs/a -> #/$defs/a",
        id="a loop below the top reference",
    ),
]

DEEPER_LOOPS = [
    pytest.param({"$defs": {"a": {"properties": {"x": {"$ref": "#/$defs/a"}}}}}, id="members"),
    pytest.param({"$defs": {"a": {"items": {"$ref": "#/$defs/a"}}}}, id="items"),
    pytest.param(
        {"$defs": {"a": {"additionalProperties": {"$ref": "#/$defs/a"}}}}, id="other members"
    ),
    pytest.param(
        {
            "$defs": {
                "a": {"properties": {"x": {"$ref": "#/$defs/b"}}},
                "b": {"items": {"$ref": "#/$defs/a"}},
            }
        },
        id="two definitions that descend",
    ),
]


class TestWhatIsRead:
    def test_the_keywords_are_exactly_those_the_contracts_use(self) -> None:
        assert SUPPORTED_KEYWORDS == DECIDED

    @pytest.mark.parametrize("keyword", UNREAD_KEYWORDS)
    def test_a_keyword_the_validator_does_not_read_is_refused(self, keyword: str) -> None:
        with pytest.raises(
            SchemaError, match=re.escape(f"#/{keyword} the keyword '{keyword}' is not one")
        ):
            small_schema(**{keyword: {}})

    @pytest.mark.parametrize(("keywords", "where"), HIDING_PLACES)
    def test_a_keyword_hidden_in_a_subschema_is_found_too(
        self, keywords: Keywords, where: str
    ) -> None:
        with pytest.raises(SchemaError, match=re.escape(f"{where} the keyword 'format'")):
            small_schema(**keywords)

    def test_the_refusal_lists_what_is_read(self) -> None:
        with pytest.raises(SchemaError, match=r"it reads \$defs, \$id, \$ref, \$schema, "):
            small_schema(oneOf=[])

    def test_the_refusal_names_the_source_of_the_schema(self) -> None:
        with pytest.raises(SchemaError, match=r"^a small schema: "):
            small_schema(oneOf=[])


class TestMalformedKeywords:
    @pytest.mark.parametrize(("keywords", "reason"), MALFORMED)
    def test_a_keyword_with_a_value_it_cannot_take_is_refused(
        self, keywords: Keywords, reason: str
    ) -> None:
        with pytest.raises(SchemaError, match=re.escape(reason)):
            small_schema(**keywords)

    @pytest.mark.parametrize("reference", BAD_REFERENCES)
    def test_only_a_definition_of_the_same_schema_can_be_referred_to(self, reference: str) -> None:
        with pytest.raises(SchemaError, match="must be a local reference such as #/\\$defs/name"):
            small_schema(**{"$ref": reference})

    def test_a_reference_to_nothing_is_refused_where_it_stands(self) -> None:
        with pytest.raises(
            SchemaError, match=r"#/properties/a/\$ref refers to #/\$defs/gone, which"
        ):
            small_schema(properties={"a": {"$ref": "#/$defs/gone"}})

    @pytest.mark.parametrize("keywords", SUBSCHEMA_ONLY_AT_THE_TOP)
    def test_what_belongs_to_the_top_of_a_contract_is_refused_below_it(
        self, keywords: Keywords
    ) -> None:
        with pytest.raises(SchemaError, match="belongs at the top of a contract"):
            small_schema(**keywords)

    @pytest.mark.parametrize("document", [[], "schema", 5, None])
    def test_a_schema_that_is_no_object_is_refused(self, document: object) -> None:
        with pytest.raises(SchemaError, match="a contract schema must be a JSON object"):
            ContractSchema(document, "a document")

    def test_a_schema_that_names_no_dialect_is_refused(self) -> None:
        with pytest.raises(SchemaError, match="names its dialect with \\$schema"):
            ContractSchema({"type": "string"}, "a document")

    def test_a_schema_of_another_dialect_is_refused(self) -> None:
        older = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "string"}

        with pytest.raises(
            SchemaError, match=re.escape("must be https://json-schema.org/draft/2020-12")
        ):
            ContractSchema(older, "a document")

    def test_a_source_must_be_named(self) -> None:
        with pytest.raises(ValueError, match="the source of a schema must be a non-empty text"):
            ContractSchema({"$schema": DIALECT}, " ")


class TestLoopsOfReferences:
    @pytest.mark.parametrize(("keywords", "loop"), IDLE_LOOPS)
    def test_a_loop_that_looks_at_no_more_of_the_instance_is_refused(
        self, keywords: Keywords, loop: str
    ) -> None:
        with pytest.raises(SchemaError, match=re.escape(f"loop without looking deeper: {loop}")):
            small_schema(**keywords)

    @pytest.mark.parametrize("keywords", DEEPER_LOOPS)
    def test_a_recursion_that_goes_deeper_into_the_instance_is_allowed(
        self, keywords: Keywords
    ) -> None:
        small_schema(**keywords)


class TestFiles:
    def test_a_schema_is_read_from_its_file_each_time(self, tmp_path: Path) -> None:
        path = tmp_path / "x.schema.json"
        path.write_text(f'{{"$schema": "{DIALECT}", "type": "string"}}', encoding="utf-8")
        before = ContractSchema.load(path).validate(5)
        path.write_text(f'{{"$schema": "{DIALECT}", "type": "integer"}}', encoding="utf-8")
        after = ContractSchema.load(path).validate(5)

        assert (len(before), len(after)) == (1, 0)

    def test_a_missing_file_is_a_schema_error_that_names_it(self, tmp_path: Path) -> None:
        with pytest.raises(SchemaError, match=r"the contract schema not found: .*nothing\.json"):
            ContractSchema.load(tmp_path / "nothing.json")

    def test_a_file_that_is_no_json_is_a_schema_error(self, tmp_path: Path) -> None:
        path = tmp_path / "x.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(SchemaError, match="is not valid JSON"):
            ContractSchema.load(path)

    def test_a_key_given_twice_is_refused_as_the_package_reader_does(self, tmp_path: Path) -> None:
        path = tmp_path / "x.json"
        path.write_text(f'{{"$schema": "{DIALECT}", "type": "string", "type": "integer"}}')

        with pytest.raises(SchemaError, match="the key 'type' appears twice"):
            ContractSchema.load(path)

    def test_a_folder_is_not_a_schema(self, tmp_path: Path) -> None:
        with pytest.raises(SchemaError, match="is not a file"):
            ContractSchema.load(tmp_path)

    def test_a_file_that_breaks_the_rules_names_itself_in_the_refusal(self, tmp_path: Path) -> None:
        path = tmp_path / "x.json"
        path.write_text(f'{{"$schema": "{DIALECT}", "oneOf": []}}', encoding="utf-8")

        with pytest.raises(SchemaError, match=f"^{tmp_path}/x.json: #/oneOf "):
            ContractSchema.load(path)


class TestBundledContracts:
    @pytest.mark.parametrize("name", ["production-package", "generation-plan", "assembly-manifest"])
    def test_the_plugin_reads_the_copies_it_ships(self, name: str) -> None:
        schema = bundled_contract(name)

        assert schema.source == str(BUNDLED_DIR / f"{name}.schema.json")

    @pytest.mark.parametrize("name", ["../x", "Production", "a b", "", "a.b"])
    def test_a_name_that_is_not_a_contract_name_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="a contract name is lower case words"):
            bundled_contract(name)

    def test_a_contract_the_plugin_does_not_ship_is_a_schema_error(self) -> None:
        with pytest.raises(SchemaError, match="not found"):
            bundled_contract("no-such-contract")
