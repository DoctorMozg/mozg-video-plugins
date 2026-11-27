"""The input check on small schemas: each rule with its path and its message."""

from __future__ import annotations

import copy
import dataclasses
import logging
from collections.abc import Mapping
from types import MappingProxyType

import pytest
from fal_inputs_docs import DAY, ENDPOINT, field, lines, lines_for, toy
from falkit.inputs import InputProblem, check_input
from falkit.inputs_refs import reference_problem
from falkit.schemas_input import InputSchema, Node

TEXT = {"type": "string"}
INTEGER = {"type": "integer"}
NULL = {"type": "null"}
SCHEMA = toy(
    {
        "prompt": TEXT,
        "aspect_ratio": TEXT,
        "image_urls": {"type": "array", "items": TEXT},
        "image_size": TEXT,
    },
    required=["prompt"],
)

UP_TO_FIVE_OR_NULL = {"anyOf": [{"type": "integer", "maximum": 5}, NULL], "default": None}
TEXT_PART = {
    "type": "object",
    "additionalProperties": False,
    "required": ["type", "text"],
    "properties": {"type": {"const": "text"}, "text": TEXT},
}
IMAGE_PART = {
    "type": "object",
    "additionalProperties": False,
    "required": ["type", "image_url"],
    "properties": {"type": {"const": "image"}, "image_url": TEXT},
}
PARTS = {"type": "array", "items": {"oneOf": [TEXT_PART, IMAGE_PART]}}
URLS = toy(
    {
        "image_url": {"anyOf": [TEXT, NULL]},
        "image_urls": {"type": "array", "items": TEXT},
        "prompt": TEXT,
        "tags": {"type": "array", "items": TEXT},
        "resolution": {"type": "string", "enum": ["720p"]},
        "count": INTEGER,
        "inputs": {"type": "array", "items": {"properties": {"text": TEXT, "audio_url": TEXT}}},
    }
)


class TestUnknownFields:
    def test_a_misspelt_field_is_named_with_the_closest_real_one(self) -> None:
        assert lines(SCHEMA, {"prompt": "x", "aspect_raito": "9:16"}) == [
            f"input/aspect_raito is not a field of {ENDPOINT}; did you mean 'aspect_ratio'?"
        ]

    def test_a_field_with_nothing_like_it_gets_no_suggestion(self) -> None:
        assert lines(SCHEMA, {"prompt": "x", "zzz": 1}) == [
            f"input/zzz is not a field of {ENDPOINT}"
        ]

    def test_the_suggestion_is_the_closest_of_several(self) -> None:
        assert lines(SCHEMA, {"prompt": "x", "image_url": "u"}) == [
            f"input/image_url is not a field of {ENDPOINT}; did you mean 'image_urls'?"
        ]

    def test_a_difference_of_case_is_a_misspelling_too(self) -> None:
        assert lines(SCHEMA, {"Prompt": "x"}) == [
            "input/prompt is required, but missing",
            f"input/Prompt is not a field of {ENDPOINT}; did you mean 'prompt'?",
        ]

    def test_every_unknown_field_is_reported_in_the_order_of_the_payload(self) -> None:
        payload = {"prompt": "x", "zzz": 1, "aaa": 2}

        assert lines(SCHEMA, payload) == [
            f"input/zzz is not a field of {ENDPOINT}",
            f"input/aaa is not a field of {ENDPOINT}",
        ]

    def test_inside_an_object_the_object_is_named_instead_of_the_endpoint(self) -> None:
        plan = toy({"plan": {"type": "object", "properties": {"name": TEXT}}})

        assert lines(plan, {"plan": {"nmae": "x"}}) == [
            "input/plan/nmae is not a field of input/plan; did you mean 'name'?"
        ]

    def test_inside_an_item_of_a_list_the_item_is_named(self) -> None:
        rows = toy({"rows": {"type": "array", "items": {"properties": {"count": INTEGER}}}})

        assert lines(rows, {"rows": [{"count": 1}, {"cuont": 2}]}) == [
            "input/rows[1]/cuont is not a field of input/rows[1]; did you mean 'count'?"
        ]

    @pytest.mark.parametrize("extra", [True, {}, {"type": "string"}])
    def test_a_shape_that_allows_further_members_lets_them_through(self, extra: object) -> None:
        loose = toy({"a": TEXT}, additionalProperties=extra)

        assert lines(loose, {"a": "x", "b": 1}) == []

    def test_a_shape_that_forbids_further_members_refuses_them_like_one_that_is_silent(
        self,
    ) -> None:
        closed = toy({"a": TEXT}, additionalProperties=False)

        assert lines(closed, {"a": "x", "b": 1}) == lines(toy({"a": TEXT}), {"a": "x", "b": 1})

    def test_an_object_that_lists_no_fields_takes_any_member(self) -> None:
        free = toy({"extra": {"type": "object"}})

        assert lines(free, {"extra": {"anything": [1, 2], "goes": None}}) == []

    def test_a_field_whose_shape_is_no_object_takes_any_value(self) -> None:
        odd = toy({"a": True, "b": {"type": "string"}})

        assert lines(odd, {"a": {"x": 1}}) == []

    def test_a_name_that_is_long_or_breaks_lines_is_folded_into_the_path(self) -> None:
        found = lines(SCHEMA, {"prompt": "x", "a\nb": 1, "k" * 100: 2})

        assert [line.split(" is not a field")[0] for line in found] == [
            "input/a b",
            "input/" + "k" * 57 + "...",
        ]

    def test_a_member_that_is_no_text_is_named_by_its_text(self) -> None:
        payload: Mapping[str, object] = {"prompt": "x", 5: 1}  # type: ignore[dict-item]

        assert lines(SCHEMA, payload) == [f"input/5 is not a field of {ENDPOINT}"]


class TestRequiredFields:
    def test_a_missing_field_is_named_by_its_path(self) -> None:
        assert lines(SCHEMA, {}) == ["input/prompt is required, but missing"]

    def test_every_missing_field_is_named_in_the_order_of_the_schema(self) -> None:
        schema = toy({"b": TEXT, "a": TEXT, "c": TEXT}, required=["b", "a", "c"])

        assert lines(schema, {"c": "x"}) == [
            "input/b is required, but missing",
            "input/a is required, but missing",
        ]

    def test_a_field_set_to_null_is_present_and_judged_by_its_type(self) -> None:
        assert lines(SCHEMA, {"prompt": None}) == ["input/prompt must be a string, got null"]

    def test_a_nullable_required_field_takes_null(self) -> None:
        schema = toy({"a": {"anyOf": [TEXT, NULL]}}, required=["a"])

        assert lines(schema, {"a": None}) == []

    def test_a_missing_field_inside_an_object_is_named_with_the_whole_path(self) -> None:
        plan = toy({"plan": {"type": "object", "properties": {"name": TEXT}, "required": ["name"]}})

        assert lines(plan, {"plan": {}}) == ["input/plan/name is required, but missing"]

    def test_the_missing_fields_come_before_the_unknown_ones(self) -> None:
        assert lines(SCHEMA, {"zzz": 1}) == [
            "input/prompt is required, but missing",
            f"input/zzz is not a field of {ENDPOINT}",
        ]

    def test_an_optional_object_that_is_left_out_has_its_required_fields_left_out_too(self) -> None:
        plan = toy({"plan": {"type": "object", "properties": {"name": TEXT}, "required": ["name"]}})

        assert lines(plan, {}) == []

    @pytest.mark.parametrize("required", ["prompt", {"prompt": 1}, 5, None, [1, None, ["x"]]])
    def test_a_required_that_is_no_list_of_names_requires_nothing(self, required: object) -> None:
        node = {"type": "object", "properties": {"prompt": TEXT}, "required": required}

        assert lines(InputSchema(ENDPOINT, DAY, 0, node), {}) == []


class TestTypes:
    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("integer", 5),
            ("integer", 5.0),
            ("integer", -3),
            ("integer", 10**30),
            ("number", 5),
            ("number", 5.5),
            ("number", 0),
            ("string", ""),
            ("string", "text"),
            ("boolean", True),
            ("boolean", False),
            ("null", None),
            ("array", []),
            ("array", [1, "a"]),
            ("array", (1, 2)),
            ("object", {}),
            ("object", {"a": 1}),
        ],
    )
    def test_a_value_of_the_declared_type_passes(self, name: str, value: object) -> None:
        assert lines_for({"type": name}, value) == []

    @pytest.mark.parametrize(
        ("name", "value", "message"),
        [
            ("integer", 5.5, "must be an integer, got 5.5"),
            ("integer", "5", 'must be an integer, got "5"'),
            ("integer", True, "must be an integer, got true"),
            ("integer", None, "must be an integer, got null"),
            ("integer", [5], "must be an integer, got [5]"),
            ("number", True, "must be a number, got true"),
            ("number", "5", 'must be a number, got "5"'),
            ("number", float("nan"), "must be a number, got NaN"),
            ("string", 5, "must be a string, got 5"),
            ("string", None, "must be a string, got null"),
            ("string", ["a"], 'must be a string, got ["a"]'),
            ("boolean", 1, "must be true or false, got 1"),
            ("boolean", 0, "must be true or false, got 0"),
            ("boolean", "true", 'must be true or false, got "true"'),
            ("null", 0, "must be null, got 0"),
            ("null", "", 'must be null, got ""'),
            ("array", "x", 'must be an array, got "x"'),
            ("array", {"a": 1}, 'must be an array, got {"a": 1}'),
            ("object", [], "must be an object, got []"),
            ("object", "x", 'must be an object, got "x"'),
        ],
    )
    def test_a_value_of_another_type_is_refused_with_the_value_found(
        self, name: str, value: object, message: str
    ) -> None:
        assert lines_for({"type": name}, value) == [f"input/x {message}"]

    def test_a_type_written_as_a_list_takes_each_of_its_types(self) -> None:
        shape = {"type": ["string", "null"]}

        assert [lines_for(shape, value) for value in ("a", None)] == [[], []]

    def test_a_value_of_none_of_them_is_refused_naming_all(self) -> None:
        assert lines_for({"type": ["string", "null"]}, 5) == [
            "input/x must be a string or null, got 5"
        ]

    def test_a_type_json_does_not_have_takes_no_value(self) -> None:
        assert lines_for({"type": "date"}, "2026-10-24") == [
            "input/x must be 'date', got \"2026-10-24\""
        ]

    def test_a_wrong_type_ends_the_checks_of_that_value(self) -> None:
        shape = {"type": "integer", "minimum": 10, "enum": [10, 20]}

        assert lines_for(shape, "a") == ['input/x must be an integer, got "a"']

    def test_a_shape_with_no_type_takes_any_value(self) -> None:
        values: list[object] = [1, "a", None, [], {}]

        assert [lines_for({}, value) for value in values] == [[]] * 5

    def test_the_value_found_is_cut_when_it_is_long(self) -> None:
        found = lines_for({"type": "integer"}, "y" * 500)

        assert len(found[0]) < 120


class TestEnumAndConst:
    def test_a_listed_value_passes(self) -> None:
        assert lines_for({"enum": ["a", "b"]}, "b") == []

    def test_a_value_that_is_not_listed_is_refused_with_the_list_and_the_value(self) -> None:
        assert lines_for({"enum": ["a", "b"]}, "c") == ['input/x must be one of "a", "b", got "c"']

    def test_a_list_of_one_value_reads_as_that_value(self) -> None:
        assert lines_for({"enum": ["a"]}, "b") == ['input/x must be "a", got "b"']

    def test_a_const_is_refused_the_same_way(self) -> None:
        assert lines_for({"const": "auto"}, "9:16") == ['input/x must be "auto", got "9:16"']

    def test_a_const_is_taken(self) -> None:
        assert lines_for({"const": "auto"}, "auto") == []

    @pytest.mark.parametrize(
        ("const", "value", "message"),
        [
            (1, True, "must be 1, got true"),
            (True, 1, "must be true, got 1"),
            (0, False, "must be 0, got false"),
        ],
    )
    def test_a_const_is_not_taken_for_a_bool_or_a_number_that_python_calls_equal(
        self, const: object, value: object, message: str
    ) -> None:
        assert lines_for({"const": const}, value) == [f"input/x {message}"]

    def test_a_const_taken_as_a_whole_float(self) -> None:
        assert lines_for({"const": 1}, 1.0) == []

    def test_a_const_of_null_takes_null_only(self) -> None:
        shape = {"const": None}

        assert (lines_for(shape, None), lines_for(shape, 0)) == (
            [],
            ["input/x must be null, got 0"],
        )

    def test_one_that_is_both_listed_and_const_is_judged_by_each(self) -> None:
        shape = {"enum": ["a", "b"], "const": "z"}

        assert lines_for(shape, "q") == [
            'input/x must be one of "a", "b", got "q"',
            'input/x must be "z", got "q"',
        ]

    def test_a_whole_float_is_the_integer_that_is_listed(self) -> None:
        assert lines_for({"enum": [1, 2]}, 2.0) == []

    @pytest.mark.parametrize("value", [True, False, "1", None])
    def test_a_bool_or_a_text_is_not_the_number_that_is_listed(self, value: object) -> None:
        assert len(lines_for({"enum": [0, 1]}, value)) == 1

    def test_a_listed_object_is_compared_by_its_content(self) -> None:
        assert lines_for({"enum": [{"a": [1, 2]}]}, {"a": [1.0, 2]}) == []

    def test_a_long_list_is_cut_with_the_count_of_all(self) -> None:
        formats = [f"fmt_{number}" for number in range(20)]
        shown = ", ".join(f'"fmt_{number}"' for number in range(16))

        assert lines_for({"enum": formats}, "nope") == [
            f'input/x must be one of {shown}, ... (20 in all), got "nope"'
        ]

    def test_numbers_in_a_row_are_cut_to_their_ends(self) -> None:
        durations = ["auto", *(str(number) for number in range(4, 31))]

        assert lines_for({"type": "string", "enum": durations}, "7.5") == [
            'input/x must be one of "auto", "4", "5", ..., "30", got "7.5"'
        ]

    @pytest.mark.parametrize("listed", ["abc", {"a": 1}, 5, None, []])
    def test_an_enum_that_is_no_list_or_is_empty_limits_nothing(self, listed: object) -> None:
        assert lines_for({"enum": listed}, "anything") == []


class TestLimits:
    @pytest.mark.parametrize(
        ("shape", "value", "message"),
        [
            ({"type": "integer", "maximum": 4}, 5, "must be at most 4, got 5"),
            ({"type": "integer", "minimum": 3000}, 100, "must be at least 3000, got 100"),
            ({"type": "number", "exclusiveMinimum": 0}, 0, "must be above 0, got 0"),
            ({"type": "string", "minLength": 3}, "ab", "must have at least 3 characters, got 2"),
            ({"type": "string", "maxLength": 3}, "abcd", "must have at most 3 characters, got 4"),
            ({"type": "array", "minItems": 2}, [1], "must have at least 2 items, got 1"),
            ({"type": "array", "maxItems": 1}, [1, 2], "must have at most 1 item, got 2"),
        ],
    )
    def test_a_value_past_a_limit_is_refused_with_the_limit_and_the_value(
        self, shape: Node, value: object, message: str
    ) -> None:
        assert lines_for(shape, value) == [f"input/x {message}"]

    @pytest.mark.parametrize(
        ("shape", "value"),
        [
            ({"type": "integer", "maximum": 4}, 4),
            ({"type": "integer", "minimum": 3000}, 3000),
            ({"type": "number", "exclusiveMinimum": 0}, 0.1),
            ({"type": "string", "minLength": 3}, "abc"),
            ({"type": "string", "maxLength": 3}, "abc"),
            ({"type": "array", "minItems": 2}, [1, 2]),
            ({"type": "array", "maxItems": 1}, [1]),
        ],
    )
    def test_a_value_on_the_limit_passes(self, shape: Node, value: object) -> None:
        assert lines_for(shape, value) == []

    def test_the_limits_of_an_item_are_checked_for_each_item(self) -> None:
        shape = {"type": "array", "items": {"type": "integer", "maximum": 3}}

        assert lines_for(shape, [1, 5, 2, 9]) == [
            "input/x[1] must be at most 3, got 5",
            "input/x[3] must be at most 3, got 9",
        ]

    def test_a_limit_of_the_list_and_one_of_its_items_are_both_reported(self) -> None:
        shape = {"type": "array", "maxItems": 1, "items": {"type": "integer", "maximum": 3}}

        assert lines_for(shape, [5, 6]) == [
            "input/x must have at most 1 item, got 2",
            "input/x[0] must be at most 3, got 5",
            "input/x[1] must be at most 3, got 6",
        ]

    def test_a_value_that_breaks_the_list_and_a_limit_is_told_both_the_list_first(self) -> None:
        shape = {"type": "integer", "enum": [10, 20], "minimum": 10}

        assert lines_for(shape, 3) == [
            "input/x must be one of 10, 20, got 3",
            "input/x must be at least 10, got 3",
        ]

    def test_a_limit_on_a_value_of_another_type_is_not_looked_at(self) -> None:
        assert lines_for({"maximum": 4, "maxLength": 1}, None) == []


class TestNesting:
    def test_an_item_of_a_list_is_named_by_its_index(self) -> None:
        shape = {"type": "array", "items": TEXT}

        assert lines_for(shape, ["a", 5, "c", None]) == [
            "input/x[1] must be a string, got 5",
            "input/x[3] must be a string, got null",
        ]

    def test_a_field_of_an_object_in_a_list_is_named_with_both(self) -> None:
        rows = {"type": "array", "items": {"properties": {"n": INTEGER}, "required": ["n"]}}

        assert lines_for(rows, [{"n": 1}, {"n": "x"}, {}]) == [
            'input/x[1]/n must be an integer, got "x"',
            "input/x[2]/n is required, but missing",
        ]

    def test_a_deep_field_is_named_by_the_whole_path(self) -> None:
        chunk = {"properties": {"duration_ms": {"type": "integer", "minimum": 3000}}}
        plan = {"type": "object", "properties": {"chunks": {"type": "array", "items": chunk}}}
        payload = {
            "x": {"chunks": [{"duration_ms": 5000}, {"duration_ms": 5000}, {"duration_ms": 10}]}
        }

        assert lines(field(plan), payload) == [
            "input/x/chunks[2]/duration_ms must be at least 3000, got 10"
        ]

    def test_a_list_in_a_list_is_named_by_both_indexes(self) -> None:
        grid = {"type": "array", "items": {"type": "array", "items": INTEGER}}

        assert lines_for(grid, [[1], [2, "z"]]) == ['input/x[1][1] must be an integer, got "z"']

    def test_a_list_with_no_shape_for_its_items_takes_any_item(self) -> None:
        assert lines_for({"type": "array"}, [1, "a", None, {"b": 2}]) == []

    def test_a_list_with_an_items_shape_that_is_no_object_takes_any_item(self) -> None:
        assert lines_for({"type": "array", "items": "string"}, [1, None]) == []

    def test_an_object_that_is_no_dict_is_still_an_object(self) -> None:
        shape = {"type": "object", "properties": {"n": INTEGER}, "required": ["n"]}

        assert lines_for(shape, MappingProxyType({"n": "x"})) == [
            'input/x/n must be an integer, got "x"'
        ]

    def test_a_list_is_taken_as_a_tuple_too(self) -> None:
        assert lines_for({"type": "array", "items": TEXT}, ("a", 5)) == [
            "input/x[1] must be a string, got 5"
        ]

    def test_an_empty_list_and_an_empty_object_have_nothing_to_check(self) -> None:
        shape = {"type": "object", "properties": {"k": {"type": "array", "items": INTEGER}}}

        assert lines(field(shape), {"x": {"k": []}}) == []


class TestChoices:
    @pytest.mark.parametrize("value", [None, 0, 5, 5.0])
    def test_a_value_that_one_shape_takes_passes(self, value: object) -> None:
        assert lines_for(UP_TO_FIVE_OR_NULL, value) == []

    def test_a_value_of_a_kind_no_shape_takes_is_refused_naming_the_kinds(self) -> None:
        assert lines_for(UP_TO_FIVE_OR_NULL, "a") == ['input/x must be an integer or null, got "a"']

    def test_a_value_of_a_kind_one_shape_takes_is_judged_by_that_shape_only(self) -> None:
        assert lines_for(UP_TO_FIVE_OR_NULL, 9) == ["input/x must be at most 5, got 9"]

    def test_a_choice_written_as_one_of_is_read_the_same_way(self) -> None:
        shape = {"oneOf": [TEXT, INTEGER]}

        assert [lines_for(shape, value) for value in ("a", 1)] == [[], []]

    def test_a_value_that_two_shapes_both_take_passes(self) -> None:
        shape = {"oneOf": [{"type": "number"}, {"type": "integer"}]}

        assert lines_for(shape, 3) == []

    def test_a_choice_inside_a_choice_is_read_through(self) -> None:
        shape = {"anyOf": [{"oneOf": [{"const": "a"}, {"const": "b"}]}, NULL]}

        assert [lines_for(shape, value) for value in ("b", None)] == [[], []]

    def test_a_shape_that_names_no_type_is_a_candidate_for_any_kind(self) -> None:
        shape = {"anyOf": [{"const": "auto"}, INTEGER]}

        assert lines_for(shape, "x") == ['input/x must be "auto", got "x"']

    def test_the_kinds_named_include_those_of_a_choice_inside_a_choice(self) -> None:
        shape = {"anyOf": [{"oneOf": [TEXT, INTEGER]}, NULL]}

        assert lines_for(shape, []) == ["input/x must be a string or an integer or null, got []"]

    def test_a_choice_that_holds_no_object_is_no_choice(self) -> None:
        assert lines_for({"anyOf": [1, "x"], "type": "string"}, "a") == []

    def test_the_keywords_beside_a_choice_are_checked_as_well(self) -> None:
        shape = {"enum": ["a", "b"], "anyOf": [TEXT, NULL]}

        assert lines_for(shape, "c") == ['input/x must be one of "a", "b", got "c"']

    def test_an_object_among_the_shapes_is_judged_field_by_field(self) -> None:
        plan = {"type": "object", "properties": {"name": TEXT}, "required": ["name"]}
        shape = {"anyOf": [plan, NULL]}

        assert lines_for(shape, {"nmae": "x"}) == [
            "input/x/name is required, but missing",
            "input/x/nmae is not a field of input/x; did you mean 'name'?",
        ]


class TestChoicesOfObjects:
    def test_each_item_may_take_another_shape(self) -> None:
        parts = [{"type": "text", "text": "hi"}, {"type": "image", "image_url": "u"}]

        assert lines_for(PARTS, parts) == []

    def test_the_shape_with_the_fewest_complaints_is_the_one_reported(self) -> None:
        assert lines_for(PARTS, [{"type": "image", "image_url": 5}]) == [
            "input/x[0]/image_url must be a string, got 5"
        ]

    def test_on_a_tie_the_first_shape_is_the_one_reported(self) -> None:
        assert lines_for(PARTS, [{}]) == [
            "input/x[0]/type is required, but missing",
            "input/x[0]/text is required, but missing",
        ]

    def test_an_item_of_the_wrong_kind_is_refused_once(self) -> None:
        assert lines_for(PARTS, ["hello"]) == ['input/x[0] must be an object, got "hello"']


class TestReferences:
    @pytest.mark.parametrize(
        "payload",
        [
            {"image_url": "@ref:plate"},
            {"image_urls": ["@ref:a", "https://x.test/y.png", "@ref:b"]},
            {"inputs": [{"audio_url": "@ref:voice"}]},
        ],
    )
    def test_a_field_that_takes_a_url_takes_a_reference(
        self, payload: Mapping[str, object]
    ) -> None:
        assert lines(URLS, payload) == []

    @pytest.mark.parametrize(
        ("payload", "path"),
        [
            ({"prompt": "@ref:plate"}, "input/prompt"),
            ({"tags": ["a", "@ref:plate"]}, "input/tags[1]"),
            ({"inputs": [{"text": "@ref:plate"}]}, "input/inputs[0]/text"),
        ],
    )
    def test_any_other_field_refuses_it_with_the_reason(
        self, payload: Mapping[str, object], path: str
    ) -> None:
        assert lines(URLS, payload) == [f"{path} {reference_problem('@ref:plate')}"]

    @pytest.mark.parametrize("field_name", ["resolution", "count"])
    def test_a_reference_in_a_field_of_a_fixed_value_or_type_is_refused_as_a_reference(
        self, field_name: str
    ) -> None:
        assert lines(URLS, {field_name: "@ref:x"}) == [
            f"input/{field_name} {reference_problem('@ref:x')}"
        ]

    def test_a_reference_in_a_url_field_of_the_wrong_shape_is_refused_for_its_shape(self) -> None:
        assert lines(URLS, {"image_urls": "@ref:x"}) == [
            'input/image_urls must be an array, got "@ref:x"'
        ]

    @pytest.mark.parametrize("text", ["x@ref:plate", " @ref:plate", "@REF:plate", "ref:plate"])
    def test_a_text_that_only_looks_like_a_reference_is_a_text(self, text: str) -> None:
        assert lines(URLS, {"prompt": text}) == []


class TestTheArguments:
    @pytest.mark.parametrize("schema", [None, "vendor/model", {"properties": {}}, 5])
    def test_the_schema_must_be_an_input_schema(self, schema: object) -> None:
        with pytest.raises(ValueError, match="schema must be an InputSchema"):
            check_input(schema, {})  # type: ignore[arg-type]

    @pytest.mark.parametrize("payload", [None, [], "x", 5, [("prompt", "x")]])
    def test_the_payload_must_be_an_object(self, payload: object) -> None:
        with pytest.raises(ValueError, match="payload must be a JSON object"):
            check_input(SCHEMA, payload)  # type: ignore[arg-type]

    def test_the_payload_is_left_as_it_was(self) -> None:
        payload = {"prompt": 5, "zzz": [1, {"a": None}], "image_urls": ["@ref:a"]}
        before = copy.deepcopy(payload)

        check_input(SCHEMA, payload)

        assert payload == before

    def test_the_same_payload_gets_the_same_answer(self) -> None:
        payload = {"zzz": 1, "prompt": 5}

        assert check_input(SCHEMA, payload) == check_input(SCHEMA, payload)

    def test_the_answer_is_a_tuple_of_problems_that_cannot_be_changed(self) -> None:
        found = check_input(SCHEMA, {})

        assert isinstance(found, tuple)
        with pytest.raises(dataclasses.FrozenInstanceError):
            found[0].path = "elsewhere"  # type: ignore[misc]

    def test_a_problem_reads_as_its_path_and_its_message(self) -> None:
        assert str(InputProblem("input/a", "is wrong")) == "input/a is wrong"

    def test_a_payload_that_is_no_dict_is_still_an_object(self) -> None:
        assert lines(SCHEMA, MappingProxyType({"prompt": 5})) == [
            "input/prompt must be a string, got 5"
        ]

    def test_a_payload_that_fits_has_no_problems(self) -> None:
        assert check_input(SCHEMA, {"prompt": "x", "image_urls": ["u"]}) == ()


class TestTheLog:
    def test_a_refusal_is_logged_with_the_endpoint_the_count_and_the_first_problem(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.inputs"):
            check_input(SCHEMA, {"prompt": 5, "zzz": 1})

        assert [record.getMessage() for record in caplog.records] == [
            f"the input for {ENDPOINT} has 2 problem(s), the first: "
            "input/prompt must be a string, got 5"
        ]

    def test_a_pass_is_logged_at_debug_only(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.inputs"):
            check_input(SCHEMA, {"prompt": "x"})

        assert caplog.records == []
