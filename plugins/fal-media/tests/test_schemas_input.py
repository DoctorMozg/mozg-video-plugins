"""The input schema of an endpoint: which fields it names, allows and limits, and how old it is."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from datetime import datetime

import pytest
from fal_inputs_docs import DAY, INPUT, schema_of
from falkit.config import STALE_AFTER_DAYS
from falkit.schemas_input import InputSchema, as_list, branches, leaves, type_names


@pytest.fixture
def schema() -> InputSchema:
    return schema_of()


class TestAge:
    @pytest.mark.parametrize(
        ("age", "stale"),
        [
            (0, False),
            (1, False),
            (STALE_AFTER_DAYS - 1, False),
            (STALE_AFTER_DAYS, False),
            (STALE_AFTER_DAYS + 1, True),
            (STALE_AFTER_DAYS + 400, True),
            (-5, False),
        ],
    )
    def test_older_than_ninety_days_is_stale(self, age: int, stale: bool) -> None:
        assert schema_of(age_days=age).is_stale is stale

    def test_the_age_and_the_day_it_was_pinned_are_kept(self, schema: InputSchema) -> None:
        assert (schema.endpoint, schema.fetched_on, schema.age_days) == ("vendor/model", DAY, 3)


class TestNames:
    def test_the_fields_are_listed_in_the_order_of_the_document(self, schema: InputSchema) -> None:
        assert schema.properties[:3] == ("prompt", "resolution", "aspect_ratio")
        assert len(schema.properties) == 11

    def test_the_required_fields_are_listed(self, schema: InputSchema) -> None:
        assert schema.required == ("prompt", "inputs")

    def test_a_schema_that_requires_nothing_has_an_empty_list(self) -> None:
        assert schema_of({"properties": {"a": {}}}).required == ()

    @pytest.mark.parametrize("required", ["prompt", {"a": 1}, 5, None])
    def test_a_required_that_is_no_list_counts_as_none(self, required: object) -> None:
        assert schema_of({"properties": {"a": {}}, "required": required}).required == ()


class TestHasField:
    @pytest.mark.parametrize(
        "path",
        [
            "prompt",
            "resolution",
            "image_urls",
            "image_size.width",
            "image_size.height",
            "inputs[].text",
            "inputs[].voice",
            "composition_plan.sections",
            "composition_plan.sections[].duration_ms",
            "composition_plan.chunks[].duration_ms",
        ],
    )
    def test_a_field_the_schema_names_is_found_at_any_depth(
        self, schema: InputSchema, path: str
    ) -> None:
        assert schema.has_field(path) is True

    @pytest.mark.parametrize(
        "path",
        [
            "video_urls",
            "Prompt",
            "prompt.text",
            "prompt[]",
            "image_urls[].name",
            "inputs.text",
            "inputs[].missing",
            "composition_plan.parts[].duration_ms",
            "image_size.depth",
            "properties",
            "type",
        ],
    )
    def test_a_field_it_does_not_name_is_not(self, schema: InputSchema, path: str) -> None:
        assert schema.has_field(path) is False

    @pytest.mark.parametrize(
        "path",
        [
            "",
            ".",
            "a.",
            ".a",
            "a..b",
            "a[",
            "a]",
            "a[]b",
            "[]",
            "a[].",
            "a.[].b",
            "a[][]",
            "inputs[][].text",
            5,
            None,
        ],
    )
    def test_a_path_that_is_not_field_names_joined_by_dots_is_refused(
        self, schema: InputSchema, path: object
    ) -> None:
        with pytest.raises(ValueError, match="path must be field names joined by dots"):
            schema.has_field(path)  # type: ignore[arg-type]

    def test_the_refused_path_is_shown(self, schema: InputSchema) -> None:
        with pytest.raises(ValueError, match=r"with \[\] after an array, got 'a\.\.b'$"):
            schema.has_field("a..b")

    def test_a_field_that_only_a_later_shape_has_is_found(self) -> None:
        shapes = [{"properties": {"x": {"type": "string"}}}, {"properties": {"y": {}}}]
        schema = schema_of({"properties": {"a": {"oneOf": shapes}}})

        assert (schema.has_field("a.x"), schema.has_field("a.y")) == (True, True)

    def test_an_array_that_only_a_later_shape_holds_is_entered(self) -> None:
        shapes = [{"type": "null"}, {"type": "array", "items": {"properties": {"t": {}}}}]
        schema = schema_of({"properties": {"a": {"anyOf": shapes}}})

        assert schema.has_field("a[].t") is True

    def test_a_property_that_is_no_object_schema_is_not_looked_into(self) -> None:
        schema = schema_of({"properties": {"ok": {"type": "string"}, "flag": True}})

        assert (schema.has_field("ok"), schema.has_field("flag")) == (True, False)


class TestValues:
    def test_an_enum_lists_its_values_in_order(self, schema: InputSchema) -> None:
        assert schema.values("resolution") == ("1K", "2K", "4K")

    def test_an_enum_inside_a_nullable_field_is_found(self, schema: InputSchema) -> None:
        assert schema.values("aspect_ratio") == ("auto", "16:9")

    def test_a_const_counts_as_a_value(self, schema: InputSchema) -> None:
        assert schema.values("thinking_level") == ("high",)

    def test_the_values_of_every_shape_of_a_field_are_joined(self, schema: InputSchema) -> None:
        assert schema.values("image_size") == ("square", "auto")

    def test_a_field_that_lists_nothing_has_no_values(self, schema: InputSchema) -> None:
        assert schema.values("prompt") == ()
        assert schema.values("num_images") == ()

    def test_a_field_that_is_not_there_has_no_values(self, schema: InputSchema) -> None:
        assert schema.values("video_urls") == ()

    def test_a_const_of_null_is_a_value(self) -> None:
        node = {"properties": {"a": {"anyOf": [{"const": None}, {"const": 0}]}}}

        assert schema_of(node).values("a") == (None, 0)

    def test_a_nested_choice_is_flattened(self) -> None:
        node = {
            "properties": {
                "a": {"anyOf": [{"enum": ["x"]}, {"oneOf": [{"enum": ["y"]}, {"const": "z"}]}]}
            }
        }

        assert schema_of(node).values("a") == ("x", "y", "z")

    def test_the_values_of_a_nested_field_are_found(self) -> None:
        node = {"properties": {"o": {"properties": {"k": {"enum": [1, 2]}}}}}

        assert schema_of(node).values("o.k") == (1, 2)

    def test_a_shape_with_an_enum_and_a_const_lists_both(self) -> None:
        node = {"properties": {"a": {"enum": ["x", "y"], "const": "z"}}}

        assert schema_of(node).values("a") == ("x", "y", "z")

    def test_an_enum_that_is_no_list_lists_nothing(self) -> None:
        assert schema_of({"properties": {"a": {"enum": "xyz"}}}).values("a") == ()


class TestLimits:
    def test_a_bound_inside_a_nullable_field_is_found(self, schema: InputSchema) -> None:
        assert schema.limits("music_length_ms", "maximum") == (600000,)
        assert schema.limits("music_length_ms", "minimum") == (3000,)

    def test_a_bound_on_the_field_itself_is_found(self, schema: InputSchema) -> None:
        assert schema.limits("prompt", "maxLength") == (50000,)
        assert schema.limits("num_images", "maximum") == (4,)

    def test_a_bound_deep_in_a_plan_is_found(self, schema: InputSchema) -> None:
        assert schema.limits("composition_plan.sections[].duration_ms", "maximum") == (120000,)

    def test_a_bound_the_field_does_not_state_is_not_there(self, schema: InputSchema) -> None:
        assert schema.limits("prompt", "maximum") == ()
        assert schema.limits("resolution", "maxLength") == ()
        assert schema.limits("missing", "maximum") == ()

    def test_each_shape_that_states_the_bound_adds_one(self) -> None:
        node = {"properties": {"a": {"anyOf": [{"maximum": 5}, {"maximum": 9}, {"type": "null"}]}}}

        assert schema_of(node).limits("a", "maximum") == (5, 9)

    @pytest.mark.parametrize("bound", ["5", True, None, [1], float("nan"), float("inf")])
    def test_a_bound_that_is_no_finite_number_is_left_out(self, bound: object) -> None:
        assert schema_of({"properties": {"a": {"maximum": bound}}}).limits("a", "maximum") == ()

    def test_a_decimal_bound_is_kept(self) -> None:
        assert schema_of({"properties": {"a": {"maximum": 1.2}}}).limits("a", "maximum") == (1.2,)


class TestDefaults:
    def test_a_default_beside_the_choice_is_found(self, schema: InputSchema) -> None:
        assert schema.defaults("aspect_ratio") == ("auto",)
        assert schema.defaults("image_size") == ("landscape_4_3",)

    def test_a_default_on_a_plain_field_is_found(self, schema: InputSchema) -> None:
        assert schema.defaults("resolution") == ("1K",)
        assert schema.defaults("num_images") == (1,)

    def test_a_default_of_null_is_a_default(self, schema: InputSchema) -> None:
        assert schema.defaults("seed") == (None,)

    def test_a_field_with_no_default_has_none(self, schema: InputSchema) -> None:
        assert schema.defaults("prompt") == ()
        assert schema.defaults("thinking_level") == ()

    def test_a_field_that_is_not_there_has_none(self, schema: InputSchema) -> None:
        assert schema.defaults("video_urls") == ()

    def test_the_default_of_a_nested_field_is_found(self, schema: InputSchema) -> None:
        assert schema.defaults("image_size.width") == (512,)


class TestAlternatives:
    def test_a_nullable_field_has_its_shape_and_null(self, schema: InputSchema) -> None:
        shapes = schema.alternatives("aspect_ratio")

        assert [shape.get("type") for shape in shapes] == ["string", "null"]

    def test_a_plain_field_has_itself_only(self, schema: InputSchema) -> None:
        assert schema.alternatives("prompt") == (INPUT["properties"]["prompt"],)  # type: ignore[index]

    def test_a_field_that_is_not_there_has_none(self, schema: InputSchema) -> None:
        assert schema.alternatives("video_urls") == ()

    def test_a_choice_that_is_no_list_or_holds_no_objects_is_ignored(self) -> None:
        node = {"properties": {"a": {"anyOf": "x"}, "b": {"oneOf": [1, "y", None]}}}
        schema = schema_of(node)

        assert schema.alternatives("a") == ({"anyOf": "x"},)
        assert schema.alternatives("b") == ({"oneOf": [1, "y", None]},)

    def test_a_property_table_that_is_no_object_names_no_field(self) -> None:
        node = {"properties": {"a": {"properties": ["b"]}, "c": {"items": "x", "type": "array"}}}
        schema = schema_of(node)

        assert schema.has_field("a.b") is False
        assert schema.has_field("c[]") is False


class TestConstruction:
    def test_it_is_a_frozen_value(self, schema: InputSchema) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            schema.age_days = 0  # type: ignore[misc]

    @pytest.mark.parametrize("endpoint", ["", "bad_id", "a b", "/a", None, 5])
    def test_an_endpoint_must_be_an_id(self, endpoint: object) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            InputSchema(endpoint, DAY, 0, INPUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fetched_on", [datetime(2026, 10, 24, 9, 0), "2026-10-24", None])
    def test_the_day_must_be_a_date_without_a_time(self, fetched_on: object) -> None:
        with pytest.raises(ValueError, match="fetched_on must be a date without a time"):
            InputSchema("vendor/model", fetched_on, 0, INPUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize("age", [1.5, "3", None, True])
    def test_the_age_must_be_a_whole_number(self, age: object) -> None:
        with pytest.raises(ValueError, match="age_days must be a whole number"):
            InputSchema("vendor/model", DAY, age, INPUT)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "node", [{}, {"properties": []}, {"properties": "a"}, {"type": "object"}]
    )
    def test_the_schema_must_have_properties(self, node: Mapping[str, object]) -> None:
        with pytest.raises(ValueError, match="schema must be an object schema with properties"):
            InputSchema("vendor/model", DAY, 0, node)


class TestSharedHelpers:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [([1, 2], [1, 2]), ([], []), ("ab", []), ((1,), []), ({"a": 1}, []), (None, []), (5, [])],
    )
    def test_only_a_list_is_a_list(self, value: object, expected: list[object]) -> None:
        assert as_list(value) == expected

    def test_the_branches_are_the_any_of_shapes_then_the_one_of_shapes(self) -> None:
        node = {"anyOf": [{"a": 1}, {"b": 2}], "oneOf": [{"c": 3}]}

        assert branches(node) == [{"a": 1}, {"b": 2}, {"c": 3}]

    def test_a_branch_that_is_no_object_is_left_out(self) -> None:
        assert branches({"anyOf": [1, "x", None, {"a": 1}], "oneOf": "y"}) == [{"a": 1}]

    def test_a_node_with_no_choice_has_no_branches(self) -> None:
        assert branches({"type": "string"}) == []

    def test_a_node_with_no_choice_is_its_own_only_shape(self) -> None:
        node = {"type": "string", "maxLength": 3}

        assert leaves(node) == [node]

    def test_the_shapes_of_a_nullable_node_are_its_branches(self) -> None:
        node = {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None}

        assert leaves(node) == [{"type": "string"}, {"type": "null"}]

    def test_a_choice_inside_a_choice_is_flattened_in_order(self) -> None:
        node = {"anyOf": [{"oneOf": [{"const": "a"}, {"const": "b"}]}, {"type": "null"}]}

        assert leaves(node) == [{"const": "a"}, {"const": "b"}, {"type": "null"}]

    def test_a_choice_that_holds_no_object_leaves_the_node_as_it_is(self) -> None:
        node = {"anyOf": [1, "x"]}

        assert leaves(node) == [node]

    @pytest.mark.parametrize(
        ("node", "names"),
        [
            ({"type": "string"}, ("string",)),
            ({"type": ["integer", "null"]}, ("integer", "null")),
            ({"type": ["string", 3, None, "null"]}, ("string", "null")),
            ({}, ()),
            ({"type": 5}, ()),
            ({"type": None}, ()),
            ({"type": {"a": 1}}, ()),
        ],
    )
    def test_the_type_is_one_name_or_a_list_of_names(
        self, node: Mapping[str, object], names: tuple[str, ...]
    ) -> None:
        assert type_names(node) == names
