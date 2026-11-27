"""The differences between two input schemas of one endpoint: each kind of row, and its corners."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Mapping

import pytest
from fal_inputs_docs import (
    DAY,
    ENDPOINT,
    PRICED,
    edited,
    field,
    shipped_schema,
    toy,
)
from falkit.inputs_limits import LIMIT_KEYWORDS
from falkit.schemas_diff import KINDS, Kind, SchemaChange, schema_changes
from falkit.schemas_input import InputSchema

STRING = {"type": "string"}
INTEGER = {"type": "integer"}
NULL = {"type": "null"}
NULLABLE_STRING = {"anyOf": [STRING, NULL]}
LIST_OF_STRINGS = {"type": "array", "items": STRING}
ROWS = {"type": "array", "items": {"type": "object", "properties": {"n": INTEGER}}}
BASE = toy({"a": STRING})


def between(before: Mapping[str, object], after: Mapping[str, object]) -> tuple[SchemaChange, ...]:
    """The differences of the one field `x` when its shape goes from the first to the second."""
    return schema_changes(field(before), field(after))


def row(kind: Kind, old: object, new: object, keyword: str = "") -> SchemaChange:
    """The row that is expected for the one field `x`."""
    return SchemaChange("x", kind, old, new, keyword)


class TestNothingChanged:
    def test_equal_schemas_differ_in_nothing(self) -> None:
        assert schema_changes(BASE, BASE) == ()

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_a_pinned_document_and_a_copy_of_it_differ_in_nothing(self, endpoint: str) -> None:
        schema = shipped_schema(endpoint)

        assert schema_changes(schema, edited(schema)) == ()

    def test_titles_descriptions_examples_and_the_order_of_fields_are_no_difference(self) -> None:
        before = toy({"a": {**STRING, "title": "A", "description": "x"}, "b": INTEGER})
        after = toy(
            {
                "b": INTEGER,
                "a": {**STRING, "title": "Alpha", "description": "y", "examples": ["q"]},
            },
            **{"x-fal-order-properties": ["b", "a"]},
        )

        assert schema_changes(before, after) == ()

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            ({"anyOf": [STRING, NULL]}, {"anyOf": [NULL, STRING]}),
            ({"anyOf": [STRING, NULL]}, {"oneOf": [STRING, NULL]}),
            ({**STRING, "enum": ["a", "b"]}, {**STRING, "enum": ["b", "a"]}),
            ({"const": "auto"}, {"enum": ["auto"]}),
            ({"enum": [{"k": [1]}]}, {"enum": [{"k": [1.0]}]}),
            ({"default": 5}, {"default": 5.0}),
            ({"default": [1, 2]}, {"default": [1.0, 2]}),
            ({"minimum": 3000}, {"minimum": 3000.0}),
            ({"maximum": "5"}, {"maximum": "6"}),
        ],
        ids=[
            "anyOf order",
            "anyOf as oneOf",
            "enum order",
            "const as one-value enum",
            "equal objects",
            "default 5 and 5.0",
            "default list",
            "limit 3000 and 3000.0",
            "a bound that is no number",
        ],
    )
    def test_a_change_of_spelling_is_no_difference(
        self, before: Mapping[str, object], after: Mapping[str, object]
    ) -> None:
        assert between(before, after) == ()


class TestFields:
    def test_a_field_that_came_is_told_with_its_types(self) -> None:
        after = toy({"a": STRING, "b": INTEGER})

        assert schema_changes(BASE, after) == (SchemaChange("b", "field_added", (), ("integer",)),)

    def test_a_field_that_went_is_told_with_the_types_it_had(self) -> None:
        before = toy({"a": STRING, "b": NULLABLE_STRING})

        assert schema_changes(before, BASE) == (
            SchemaChange("b", "field_removed", ("string", "null"), ()),
        )

    def test_a_field_with_no_declared_type_comes_with_no_types(self) -> None:
        after = toy({"a": STRING, "b": {}})

        assert schema_changes(BASE, after) == (SchemaChange("b", "field_added", (), ()),)

    def test_an_object_that_came_is_one_row_and_not_one_for_each_member(self) -> None:
        plan = {"type": "object", "properties": {"n": INTEGER, "m": STRING}, "required": ["n"]}
        after = toy({"a": STRING, "plan": plan})

        assert schema_changes(BASE, after) == (
            SchemaChange("plan", "field_added", (), ("object",)),
        )

    def test_a_subtree_that_came_is_one_row_however_deep_it_goes(self) -> None:
        plan = {"type": "object", "properties": {"rows": ROWS}}
        after = toy({"a": STRING, "plan": plan})

        assert schema_changes(BASE, after) == (
            SchemaChange("plan", "field_added", (), ("object",)),
        )

    def test_a_subtree_that_went_is_one_row_however_deep_it_goes(self) -> None:
        plan = {"type": "object", "properties": {"rows": ROWS}}
        before = toy({"a": STRING, "plan": plan})

        assert schema_changes(before, BASE) == (
            SchemaChange("plan", "field_removed", ("object",), ()),
        )

    def test_an_object_that_went_is_one_row_too(self) -> None:
        plan = {"type": "object", "properties": {"n": INTEGER, "m": STRING}, "required": ["n"]}
        before = toy({"a": STRING, "plan": plan})

        assert schema_changes(before, BASE) == (
            SchemaChange("plan", "field_removed", ("object",), ()),
        )

    def test_a_member_that_came_to_an_object_is_told_at_its_path(self) -> None:
        before = toy({"plan": {"type": "object", "properties": {"n": INTEGER}}})
        after = toy({"plan": {"type": "object", "properties": {"n": INTEGER, "m": STRING}}})

        assert schema_changes(before, after) == (
            SchemaChange("plan.m", "field_added", (), ("string",)),
        )

    def test_a_member_that_came_to_the_items_of_a_list_is_told_at_its_path(self) -> None:
        item = {"type": "object", "properties": {"n": INTEGER, "m": STRING}}
        after = toy({"rows": {"type": "array", "items": item}})

        assert schema_changes(toy({"rows": ROWS}), after) == (
            SchemaChange("rows[].m", "field_added", (), ("string",)),
        )

    def test_the_items_of_a_list_are_no_field_of_their_own(self) -> None:
        before = toy({"tags": LIST_OF_STRINGS})
        after = toy({"tags": {"type": "array", "items": INTEGER}})

        assert schema_changes(before, after) == (
            SchemaChange("tags[]", "type_changed", ("string",), ("integer",)),
        )

    def test_a_text_that_became_a_list_is_one_type_change_and_no_field_added(self) -> None:
        assert schema_changes(toy({"tags": STRING}), toy({"tags": LIST_OF_STRINGS})) == (
            SchemaChange("tags", "type_changed", ("string",), ("array",)),
        )

    def test_a_list_that_became_a_text_is_one_type_change_too(self) -> None:
        assert schema_changes(toy({"tags": LIST_OF_STRINGS}), toy({"tags": STRING})) == (
            SchemaChange("tags", "type_changed", ("array",), ("string",)),
        )

    def test_a_field_that_came_required_is_told_as_added_and_as_required(self) -> None:
        after = toy({"a": STRING, "b": INTEGER}, required=["b"])

        assert schema_changes(BASE, after) == (
            SchemaChange("b", "field_added", (), ("integer",)),
            SchemaChange("b", "required_gained", False, True),
        )

    def test_a_required_field_that_went_is_told_as_removed_and_as_no_longer_required(self) -> None:
        before = toy({"a": STRING, "b": INTEGER}, required=["b"])

        assert schema_changes(before, BASE) == (
            SchemaChange("b", "field_removed", ("integer",), ()),
            SchemaChange("b", "required_lost", True, False),
        )

    def test_rows_follow_the_new_document_and_the_fields_that_went_come_last(self) -> None:
        before = toy({"a": STRING, "b": STRING, "c": STRING})
        after = toy({"c": INTEGER, "d": STRING, "a": STRING})

        assert [(change.path, change.kind) for change in schema_changes(before, after)] == [
            ("c", "type_changed"),
            ("d", "field_added"),
            ("b", "field_removed"),
        ]


class TestRequired:
    def test_a_field_that_became_required(self) -> None:
        assert schema_changes(BASE, toy({"a": STRING}, required=["a"])) == (
            SchemaChange("a", "required_gained", False, True),
        )

    def test_a_field_that_stopped_being_required(self) -> None:
        assert schema_changes(toy({"a": STRING}, required=["a"]), BASE) == (
            SchemaChange("a", "required_lost", True, False),
        )

    def test_a_member_of_a_list_item_that_became_required(self) -> None:
        item = {"type": "object", "properties": {"n": INTEGER}, "required": ["n"]}
        after = toy({"rows": {"type": "array", "items": item}})

        assert schema_changes(toy({"rows": ROWS}), after) == (
            SchemaChange("rows[].n", "required_gained", False, True),
        )

    def test_a_field_required_in_both_is_no_difference(self) -> None:
        schema = toy({"a": STRING}, required=["a"])

        assert schema_changes(schema, schema) == ()


class TestTypes:
    @pytest.mark.parametrize(
        ("before", "after", "old", "new"),
        [
            (STRING, INTEGER, ("string",), ("integer",)),
            (INTEGER, {"type": "number"}, ("integer",), ("number",)),
            (STRING, NULLABLE_STRING, ("string",), ("string", "null")),
            (NULLABLE_STRING, STRING, ("string", "null"), ("string",)),
            ({}, STRING, (), ("string",)),
            ({"anyOf": [STRING, INTEGER]}, STRING, ("string", "integer"), ("string",)),
        ],
        ids=[
            "string to integer",
            "integer to number",
            "nullable",
            "not nullable",
            "typed",
            "choice",
        ],
    )
    def test_a_change_of_types_is_one_row_with_the_types_before_and_after(
        self,
        before: Mapping[str, object],
        after: Mapping[str, object],
        old: tuple[str, ...],
        new: tuple[str, ...],
    ) -> None:
        assert between(before, after) == (row("type_changed", old, new),)


class TestValues:
    def test_a_value_that_joined_the_list(self) -> None:
        assert between({"enum": ["a"]}, {"enum": ["a", "b"]}) == (row("values_added", (), ("b",)),)

    def test_a_value_that_left_the_list(self) -> None:
        assert between({"enum": ["a", "b"]}, {"enum": ["a"]}) == (
            row("values_removed", ("b",), ()),
        )

    def test_values_that_joined_and_left_are_two_rows_the_joined_first(self) -> None:
        assert between({"enum": ["a", "b"]}, {"enum": ["b", "c", "d"]}) == (
            row("values_added", (), ("c", "d")),
            row("values_removed", ("a",), ()),
        )

    def test_a_list_that_appeared_where_there_was_none(self) -> None:
        assert between(STRING, {**STRING, "enum": ["a", "b"]}) == (
            row("values_added", (), ("a", "b")),
        )

    def test_a_list_that_disappeared(self) -> None:
        assert between({**STRING, "enum": ["a", "b"]}, STRING) == (
            row("values_removed", ("a", "b"), ()),
        )

    def test_a_bool_and_a_number_are_not_the_same_value(self) -> None:
        assert between({"enum": [1]}, {"enum": [True]}) == (
            row("values_added", (), (True,)),
            row("values_removed", (1,), ()),
        )

    def test_a_bool_next_to_the_number_one_in_one_list_is_a_value_of_its_own(self) -> None:
        assert between({"enum": []}, {"enum": [1, True, 1.0]}) == (
            row("values_added", (), (1, True)),
        )

    def test_a_value_several_alternatives_list_is_told_once(self) -> None:
        after = {"anyOf": [{"enum": ["a", "b"]}, {"enum": ["b"]}]}

        assert between({"enum": ["a"]}, after) == (row("values_added", (), ("b",)),)

    def test_a_const_that_changed(self) -> None:
        assert between({"const": "a"}, {"const": "b"}) == (
            row("values_added", (), ("b",)),
            row("values_removed", ("a",), ()),
        )

    def test_a_value_listed_for_the_items_of_a_list(self) -> None:
        before = toy({"tags": {"type": "array", "items": {"enum": ["a"]}}})
        after = toy({"tags": {"type": "array", "items": {"enum": ["a", "b"]}}})

        assert schema_changes(before, after) == (
            SchemaChange("tags[]", "values_added", (), ("b",)),
        )


class TestDefaults:
    def test_a_default_that_changed(self) -> None:
        assert between({"default": 1}, {"default": 2}) == (row("default_changed", (1,), (2,)),)

    def test_a_default_that_appeared(self) -> None:
        assert between({}, {"default": 2}) == (row("default_changed", (), (2,)),)

    def test_a_default_that_went(self) -> None:
        assert between({"default": 2}, {}) == (row("default_changed", (2,), ()),)

    def test_a_default_of_null_is_a_default(self) -> None:
        assert between({}, {"default": None}) == (row("default_changed", (), (None,)),)

    def test_a_boolean_default_is_not_the_number(self) -> None:
        assert between({"default": True}, {"default": 1}) == (
            row("default_changed", (True,), (1,)),
        )

    def test_a_default_that_is_a_list_is_compared_deeply(self) -> None:
        assert between({"default": [1, 2]}, {"default": [1, 3]}) == (
            row("default_changed", ([1, 2],), ([1, 3],)),
        )

    def test_a_default_that_several_alternatives_state_is_told_once(self) -> None:
        def either(default: int) -> InputSchema:
            member = {"n": {"default": default}}
            options = [{"properties": member}, {"properties": {**member, "m": STRING}}]
            return toy({"x": {"oneOf": options}})

        assert schema_changes(either(1), either(2)) == (
            SchemaChange("x.n", "default_changed", (1,), (2,)),
        )

    def test_a_default_inside_an_object(self) -> None:
        def plan(default: int) -> InputSchema:
            return toy({"plan": {"type": "object", "properties": {"n": {"default": default}}}})

        assert schema_changes(plan(1), plan(2)) == (
            SchemaChange("plan.n", "default_changed", (1,), (2,)),
        )


class TestLimits:
    @pytest.mark.parametrize("keyword", LIMIT_KEYWORDS)
    def test_a_limit_that_changed(self, keyword: str) -> None:
        assert between({keyword: 5}, {keyword: 7}) == (row("limit_changed", (5,), (7,), keyword),)

    @pytest.mark.parametrize("keyword", LIMIT_KEYWORDS)
    def test_a_limit_that_appeared(self, keyword: str) -> None:
        assert between({}, {keyword: 7}) == (row("limit_changed", (), (7,), keyword),)

    @pytest.mark.parametrize("keyword", LIMIT_KEYWORDS)
    def test_a_limit_that_went(self, keyword: str) -> None:
        assert between({keyword: 7}, {}) == (row("limit_changed", (7,), (), keyword),)

    def test_two_limits_that_changed_are_two_rows_in_the_order_of_the_keywords(self) -> None:
        before = {"minimum": 1, "maximum": 4}
        after = {"maximum": 8, "minimum": 2}

        assert between(before, after) == (
            row("limit_changed", (1,), (2,), "minimum"),
            row("limit_changed", (4,), (8,), "maximum"),
        )

    def test_a_limit_one_alternative_of_a_choice_states(self) -> None:
        def nullable(bound: int) -> dict[str, object]:
            return {"anyOf": [{"type": "integer", "maximum": bound}, NULL]}

        assert between(nullable(5), nullable(6)) == (row("limit_changed", (5,), (6,), "maximum"),)

    def test_a_bound_that_several_alternatives_state_is_told_once(self) -> None:
        def many(bound: int) -> dict[str, object]:
            return {"oneOf": [{"maximum": bound, "title": str(n)} for n in range(3)]}

        assert between(many(5), many(6)) == (row("limit_changed", (5,), (6,), "maximum"),)

    def test_different_bounds_of_different_alternatives_are_all_told(self) -> None:
        def pair(second: int) -> dict[str, object]:
            return {"anyOf": [{"maximum": 5}, {"maximum": second}]}

        assert between(pair(7), pair(8)) == (row("limit_changed", (5, 7), (5, 8), "maximum"),)

    def test_a_limit_on_the_items_of_a_list(self) -> None:
        def tags(bound: int) -> InputSchema:
            return toy({"tags": {"type": "array", "items": {**STRING, "maxLength": bound}}})

        assert schema_changes(tags(5), tags(9)) == (
            SchemaChange("tags[]", "limit_changed", (5,), (9,), "maxLength"),
        )


class TestWhatIsTold:
    def test_every_change_of_one_field_is_told_in_the_order_of_the_kinds(self) -> None:
        before = toy({"n": {"type": "integer", "enum": [1, 2], "default": 1, "maximum": 4}})
        after = toy(
            {"n": {"type": "number", "enum": [2, 3], "default": 3, "maximum": 8}}, required=["n"]
        )

        assert [change.kind for change in schema_changes(before, after)] == [
            "required_gained",
            "type_changed",
            "values_added",
            "values_removed",
            "default_changed",
            "limit_changed",
        ]

    def test_every_kind_a_field_can_change_in_is_told_in_one_call(self) -> None:
        before = toy(
            {"gone": INTEGER, "kind": {**STRING, "enum": ["a", "b"], "default": "a"}, "n": INTEGER}
        )
        after = toy(
            {
                "kind": {**STRING, "enum": ["b", "c"], "default": "c"},
                "n": {**INTEGER, "maximum": 4},
            },
            required=["kind"],
        )

        assert [(change.path, change.kind) for change in schema_changes(before, after)] == [
            ("kind", "required_gained"),
            ("kind", "values_added"),
            ("kind", "values_removed"),
            ("kind", "default_changed"),
            ("n", "limit_changed"),
            ("gone", "field_removed"),
        ]

    def test_the_schemas_compared_are_left_as_they_were(self) -> None:
        before = toy({"a": {**STRING, "enum": ["a"]}})
        after = toy({"a": {**STRING, "enum": ["b"]}}, required=["a"])
        kept = (repr(before.schema), repr(after.schema))

        schema_changes(before, after)

        assert (repr(before.schema), repr(after.schema)) == kept


class TestWhatIsRefused:
    def test_the_old_schema_must_be_an_input_schema(self) -> None:
        with pytest.raises(ValueError, match="old must be an InputSchema, got "):
            schema_changes({"properties": {}}, BASE)  # type: ignore[arg-type]

    def test_the_new_schema_must_be_an_input_schema(self) -> None:
        with pytest.raises(ValueError, match="new must be an InputSchema, got "):
            schema_changes(BASE, None)  # type: ignore[arg-type]

    def test_schemas_of_two_endpoints_cannot_be_compared(self) -> None:
        other = InputSchema("vendor/other", DAY, 0, BASE.schema)

        with pytest.raises(
            ValueError,
            match=f"cannot compare the input of '{ENDPOINT}' with the input of 'vendor/other'",
        ):
            schema_changes(BASE, other)


class TestRowText:
    @pytest.mark.parametrize(
        ("change", "text"),
        [
            (SchemaChange("b", "field_added", (), ("integer",)), "b: added (integer)"),
            (SchemaChange("b", "field_added", (), ("string", "null")), "b: added (string or null)"),
            (SchemaChange("b", "field_added", (), ()), "b: added (no type)"),
            (SchemaChange("b", "field_removed", ("integer",), ()), "b: removed (it was integer)"),
            (SchemaChange("a", "required_gained", False, True), "a: became required"),
            (SchemaChange("a", "required_lost", True, False), "a: is no longer required"),
            (
                SchemaChange("a", "type_changed", ("string",), ("integer", "null")),
                "a: type changed from string to integer or null",
            ),
            (
                SchemaChange("a", "values_added", (), ("b", "c")),
                'a: allowed values added: "b", "c"',
            ),
            (SchemaChange("a", "values_removed", ("x",), ()), 'a: allowed values removed: "x"'),
            (SchemaChange("a", "default_changed", (1,), (2,)), "a: default changed from 1 to 2"),
            (
                SchemaChange("a", "default_changed", (), (None,)),
                "a: default changed from none to null",
            ),
            (SchemaChange("a", "default_changed", (1,), ()), "a: default changed from 1 to none"),
            (
                SchemaChange("a", "default_changed", (1, 2), (3,)),
                "a: default changed from 1, 2 to 3",
            ),
            (
                SchemaChange("a", "limit_changed", (1, 2), (), "maximum"),
                "a: maximum changed from 1, 2 to none",
            ),
            (
                SchemaChange("a", "limit_changed", (4,), (8,), "maximum"),
                "a: maximum changed from 4 to 8",
            ),
            (
                SchemaChange("a", "limit_changed", (), (3,), "minLength"),
                "a: minLength changed from none to 3",
            ),
        ],
    )
    def test_a_row_reads_as_one_line(self, change: SchemaChange, text: str) -> None:
        assert str(change) == text

    @pytest.mark.parametrize("kind", KINDS)
    def test_every_kind_has_a_line(self, kind: Kind) -> None:
        change = SchemaChange("a", kind, (), ())

        assert str(change).startswith("a: ")

    def test_a_long_value_is_cut(self) -> None:
        change = SchemaChange("a", "default_changed", ("x" * 500,), ("y" * 500,))

        assert len(str(change)) < 200

    @pytest.mark.parametrize("value", ["string", None, ["string"]], ids=["text", "none", "list"])
    def test_a_row_made_by_hand_with_values_that_are_no_tuples_still_reads(
        self, value: object
    ) -> None:
        change = SchemaChange("a", "type_changed", value, value)

        assert str(change) == "a: type changed from no type to no type"

    def test_the_kinds_are_these_nine(self) -> None:
        assert KINDS == (
            "field_added",
            "field_removed",
            "required_gained",
            "required_lost",
            "type_changed",
            "values_added",
            "values_removed",
            "default_changed",
            "limit_changed",
        )

    def test_a_row_cannot_be_changed(self) -> None:
        change = SchemaChange("a", "field_added", (), ())

        with pytest.raises(dataclasses.FrozenInstanceError):
            change.path = "b"  # type: ignore[misc]


class TestTheLog:
    def test_differences_are_logged_with_the_endpoint_the_number_and_the_first(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        after = toy({"a": STRING, "b": INTEGER}, required=["a"])

        with caplog.at_level(logging.INFO, logger="falkit.schemas_diff"):
            schema_changes(BASE, after)

        assert [record.getMessage() for record in caplog.records] == [
            f"the input of {ENDPOINT} differs in 2 place(s), the first: a: became required"
        ]

    def test_no_difference_is_logged_at_debug_only(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.schemas_diff"):
            schema_changes(BASE, BASE)

        assert caplog.records == []
