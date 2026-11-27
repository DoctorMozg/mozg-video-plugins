"""The helper for contract examples: folder listing, strict reading, schema fit, property paths."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_contract_docs import (
    as_list,
    as_object,
    contract_schema,
    document_property_paths,
    example_files,
    load_example,
    schema_errors,
    schema_property_paths,
)
from falkit.strict_json import StrictJsonError

WriteFile = Callable[[str, bytes | str], Path]

DEMO_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "items": {"type": "array", "items": {"$ref": "#/$defs/item"}},
        "options": {"type": "object", "properties": {"deep": {"type": "boolean"}}},
    },
    "$defs": {
        "item": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
        }
    },
}


@pytest.fixture
def demo_contracts_dir(make_file: WriteFile) -> Path:
    return make_file("contracts/demo/schema.json", json.dumps(DEMO_SCHEMA)).parents[1]


class TestTypedAccess:
    @pytest.mark.parametrize("value", [None, [], "text", 5, True])
    def test_a_value_that_is_no_object_is_refused_by_name(self, value: object) -> None:
        with pytest.raises(TypeError, match="the thing must be a JSON object"):
            as_object(value, "the thing")

    @pytest.mark.parametrize("value", [None, {}, "text", 5, True])
    def test_a_value_that_is_no_list_is_refused_by_name(self, value: object) -> None:
        with pytest.raises(TypeError, match="the thing must be a JSON list"):
            as_list(value, "the thing")

    def test_an_object_and_a_list_come_back_as_they_are(self) -> None:
        assert as_object({"a": 1}, "x") == {"a": 1}
        assert as_list([1, 2], "x") == [1, 2]


class TestExampleFiles:
    def test_the_json_files_of_the_folder_come_in_name_order(
        self, make_file: WriteFile, tmp_path: Path
    ) -> None:
        make_file("contracts/demo/examples/b.json", "{}")
        make_file("contracts/demo/examples/a.json", "{}")
        make_file("contracts/demo/examples/notes.md", "text")

        found = example_files("demo", tmp_path / "contracts")

        assert [path.name for path in found] == ["a.json", "b.json"]

    def test_a_folder_inside_the_examples_is_not_searched(
        self, make_file: WriteFile, tmp_path: Path
    ) -> None:
        make_file("contracts/demo/examples/a.json", "{}")
        make_file("contracts/demo/examples/deeper/b.json", "{}")

        found = example_files("demo", tmp_path / "contracts")

        assert [path.name for path in found] == ["a.json"]

    def test_an_empty_folder_gives_an_empty_list(self, tmp_path: Path) -> None:
        (tmp_path / "contracts" / "demo" / "examples").mkdir(parents=True)

        assert example_files("demo", tmp_path / "contracts") == []

    def test_a_missing_folder_names_the_contract(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="no examples folder for the contract demo"):
            example_files("demo", tmp_path / "contracts")


class TestLoadExample:
    def test_an_object_is_read(self, make_file: WriteFile) -> None:
        path = make_file("a.json", '{"a": [1, 2.5, null]}')

        assert load_example(path) == {"a": [1, 2.5, None]}

    def test_a_repeated_key_is_refused_as_falkit_refuses_it(self, make_file: WriteFile) -> None:
        path = make_file("a.json", '{"a": 1, "a": 2}')

        with pytest.raises(StrictJsonError, match="appears twice"):
            load_example(path)

    def test_a_non_finite_number_is_refused(self, make_file: WriteFile) -> None:
        path = make_file("a.json", '{"a": NaN}')

        with pytest.raises(StrictJsonError, match="not a finite JSON number"):
            load_example(path)

    def test_a_document_that_is_a_list_is_refused_by_file_name(self, make_file: WriteFile) -> None:
        path = make_file("a.json", "[1]")

        with pytest.raises(TypeError, match=r"the example a\.json must be a JSON object"):
            load_example(path)

    def test_a_missing_file_is_reported(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="example not found"):
            load_example(tmp_path / "missing.json")


class TestContractSchema:
    @pytest.mark.parametrize("contract", ["generation-plan", "generation-ledger", "review-page"])
    def test_the_contracts_falkit_reads_or_writes_are_found_by_name(self, contract: str) -> None:
        assert contract_schema(contract)["$id"] == f"urn:mozg-video:contract:{contract}"

    def test_an_unknown_contract_is_reported(self) -> None:
        with pytest.raises(FileNotFoundError, match="contract schema not found"):
            contract_schema("no-such-contract")

    def test_a_schema_that_is_no_object_is_refused_by_contract_name(
        self, make_file: WriteFile, tmp_path: Path
    ) -> None:
        make_file("contracts/demo/schema.json", "[]")

        with pytest.raises(TypeError, match="the schema of demo must be a JSON object"):
            contract_schema("demo", tmp_path / "contracts")


class TestSchemaErrors:
    def test_a_document_that_fits_has_no_complaint(self, demo_contracts_dir: Path) -> None:
        document = {"name": "x", "items": [{"id": "a", "tags": ["t"]}], "options": {"deep": True}}

        assert schema_errors("demo", document, demo_contracts_dir) == []

    @pytest.mark.parametrize(
        ("document", "complaint"),
        [
            ({}, "<root>: 'name' is a required property"),
            (
                {"name": "x", "extra": 1},
                "<root>: Additional properties are not allowed ('extra' was unexpected)",
            ),
            ({"name": "x", "items": [{}]}, "items/0: 'id' is a required property"),
            ({"name": 5}, "name: 5 is not of type 'string'"),
            (
                {"name": "x", "options": {"deep": "yes"}},
                "options/deep: 'yes' is not of type 'boolean'",
            ),
        ],
        ids=["required", "unknown key", "nested required", "wrong type", "nested wrong type"],
    )
    def test_a_complaint_names_where_the_document_breaks_the_schema(
        self, demo_contracts_dir: Path, document: object, complaint: str
    ) -> None:
        assert schema_errors("demo", document, demo_contracts_dir) == [complaint]

    def test_several_complaints_come_in_a_stable_order(self, demo_contracts_dir: Path) -> None:
        document = {"items": [{}], "extra": 1}

        assert schema_errors("demo", document, demo_contracts_dir) == [
            "<root>: 'name' is a required property",
            "<root>: Additional properties are not allowed ('extra' was unexpected)",
            "items/0: 'id' is a required property",
        ]

    def test_a_document_that_is_no_object_is_a_complaint_at_the_root(
        self, demo_contracts_dir: Path
    ) -> None:
        assert schema_errors("demo", [], demo_contracts_dir) == [
            "<root>: [] is not of type 'object'"
        ]


class TestSchemaPropertyPaths:
    def test_references_lists_and_nested_objects_are_followed(self) -> None:
        assert schema_property_paths(DEMO_SCHEMA) == {
            "name",
            "items",
            "items[].id",
            "items[].tags",
            "options",
            "options.deep",
        }

    @pytest.mark.parametrize(
        ("contract", "path"),
        [
            ("generation-plan", "defaults.generate_audio"),
            ("generation-plan", "requests[].depends_on"),
            ("generation-plan", "requests[].expect.fps"),
            ("generation-plan", "requests[].links.cue_id"),
            ("generation-ledger", "created_at"),
            ("generation-ledger", "entries[].error.message_redacted"),
            ("generation-ledger", "entries[].files[].probe.audio_codec"),
            ("generation-ledger", "entries[].links.narration_id"),
        ],
    )
    def test_the_shipped_schemas_show_their_nested_properties(
        self, contract: str, path: str
    ) -> None:
        assert path in schema_property_paths(contract_schema(contract))

    def test_a_schema_without_properties_has_none(self) -> None:
        assert schema_property_paths({"type": "object"}) == set()

    def test_a_reference_to_a_missing_definition_fails_loudly(self) -> None:
        schema: dict[str, object] = {"properties": {"a": {"$ref": "#/$defs/missing"}}}

        with pytest.raises(KeyError, match="missing"):
            schema_property_paths(schema)

    def test_a_node_that_is_no_object_is_reported_where_it_sits(self) -> None:
        with pytest.raises(TypeError, match="the schema at a must be a JSON object"):
            schema_property_paths({"properties": {"a": True}})


class TestDocumentPropertyPaths:
    def test_keys_of_objects_inside_lists_get_the_list_mark(self) -> None:
        document = {"a": {"b": 1}, "c": [{"d": 1}, {"e": [{"f": 2}]}], "g": []}

        assert document_property_paths(document) == {
            "a",
            "a.b",
            "c",
            "c[].d",
            "c[].e",
            "c[].e[].f",
            "g",
        }

    @pytest.mark.parametrize("document", [{}, [], "text", 5, None, [1, [2]]])
    def test_a_document_with_no_keys_has_no_paths(self, document: object) -> None:
        assert document_property_paths(document) == set()

    def test_a_key_that_holds_nothing_still_counts(self) -> None:
        assert document_property_paths({"a": None, "b": {}}) == {"a", "b"}
