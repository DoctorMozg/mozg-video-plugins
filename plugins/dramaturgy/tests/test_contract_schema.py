"""The contract validator: each keyword as JSON Schema means it, not as Python would read it."""

from __future__ import annotations

import pytest
from dramakit.contract_schema import ContractSchema
from schema_cases import (
    ARRAYS,
    COMBINING,
    EQUALITY,
    ID,
    NUMBERS,
    OBJECTS,
    PLACES,
    REFERENCES,
    STRINGS,
    TYPES,
    Keywords,
)
from schema_docs import Pair, pairs, small_schema


class TestKeywords:
    @pytest.mark.parametrize(("keywords", "instance", "expected"), TYPES)
    def test_types(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), EQUALITY)
    def test_equality_of_values(
        self, keywords: Keywords, instance: object, expected: list[Pair]
    ) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), STRINGS)
    def test_strings(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), NUMBERS)
    def test_numbers(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), ARRAYS)
    def test_arrays(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), OBJECTS)
    def test_objects(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), COMBINING)
    def test_combined_schemas(
        self, keywords: Keywords, instance: object, expected: list[Pair]
    ) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), PLACES)
    def test_places_of_problems(
        self, keywords: Keywords, instance: object, expected: list[Pair]
    ) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected

    @pytest.mark.parametrize(("keywords", "instance", "expected"), REFERENCES)
    def test_references(self, keywords: Keywords, instance: object, expected: list[Pair]) -> None:
        assert pairs(small_schema(**keywords).validate(instance)) == expected


@pytest.fixture
def schema() -> ContractSchema:
    return small_schema(
        **ID,
        type="object",
        required=["name", "age"],
        properties={
            "name": {"$ref": "#/$defs/id", "minLength": 2},
            "age": {"type": "integer", "minimum": 0},
            "tags": {"type": "array", "uniqueItems": True, "items": {"type": "string"}},
        },
        additionalProperties=False,
    )


class TestWhatIsReported:
    def test_every_problem_is_reported_in_the_order_the_schema_states_its_keywords(
        self, schema: ContractSchema
    ) -> None:
        document = {"name": "x", "age": -1, "tags": ["a", 7, "a"], "extra": True}

        found = pairs(schema.validate(document))

        assert found == [
            ("name", "minLength"),
            ("age", "minimum"),
            ("tags[2]", "uniqueItems"),
            ("tags[1]", "type"),
            ("extra", "additionalProperties"),
        ]

    def test_a_document_that_fits_has_no_problem(self, schema: ContractSchema) -> None:
        assert schema.validate({"name": "Mara", "age": 31, "tags": ["a", "b"]}) == []

    def test_a_problem_says_where_in_the_schema_its_keyword_stands(
        self, schema: ContractSchema
    ) -> None:
        found = schema.validate({"name": 5, "age": 1})

        assert [(problem.schema_path, problem.keyword) for problem in found] == [
            ("#/$defs/id/type", "type"),
        ]

    def test_a_keyword_that_is_reached_by_a_reference_is_placed_in_the_definition(
        self, schema: ContractSchema
    ) -> None:
        found = schema.validate({"name": "a", "age": 1})

        assert found[0].schema_path == "#/properties/name/minLength"

    def test_the_message_quotes_the_value_with_its_newline_spelled_out(self) -> None:
        schema = small_schema(pattern="^[0-9]+$")

        (problem,) = schema.validate("12\n")

        assert problem.message == "'12\\n' does not match the pattern '^[0-9]+$'"

    def test_the_message_of_an_enum_lists_the_choices(self) -> None:
        (problem,) = small_schema(enum=["a", "b"]).validate("c")

        assert problem.message == "'c' is not one of 'a', 'b'"

    def test_the_message_of_a_missing_member_needs_no_value(self) -> None:
        (problem,) = small_schema(required=["id"]).validate({})

        assert (problem.path, problem.message) == ("id", "member is required but missing")

    def test_a_repeated_item_names_the_first_one(self) -> None:
        (problem,) = small_schema(uniqueItems=True).validate(["a", "b", "a"])

        assert (problem.path, problem.message) == ("[2]", "item repeats the one at [0]")

    def test_an_alternative_that_fails_says_why_each_one_failed(self) -> None:
        schema = small_schema(anyOf=[{"required": ["shot_id"]}, {"required": ["range_s"]}])

        (problem,) = schema.validate({})

        assert problem.message == (
            "fits none of the 2 alternatives: (1) shot_id: member is required but missing; "
            "(2) range_s: member is required but missing"
        )

    def test_a_forbidden_schema_is_spelled_out_in_the_message(self) -> None:
        (problem,) = small_schema(**{"not": {"required": ["x"]}}).validate({"x": 1})

        assert problem.message == 'fits a schema it must not fit: {"required": ["x"]}'

    def test_a_long_value_is_cut_in_the_message(self) -> None:
        (problem,) = small_schema(type="integer").validate("x" * 500)

        assert len(problem.message) < 100
