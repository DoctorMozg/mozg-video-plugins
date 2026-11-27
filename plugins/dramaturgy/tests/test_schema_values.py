"""JSON Schema's types and equality, where Python would call `true` a number and `1` equal to it."""

from __future__ import annotations

import re

import pytest
from dramakit.schema_values import (
    TYPE_NAMES,
    integer_of,
    is_type,
    number_of,
    same_value,
    value_key,
)

TYPES = [
    pytest.param(True, "integer", False, id="true is no integer"),
    pytest.param(True, "number", False, id="true is no number"),
    pytest.param(False, "number", False, id="false is no number"),
    pytest.param(True, "boolean", True, id="true is a boolean"),
    pytest.param(1, "boolean", False, id="1 is no boolean"),
    pytest.param(0, "boolean", False, id="0 is no boolean"),
    pytest.param(1.0, "integer", True, id="1.0 is an integer"),
    pytest.param(1.5, "integer", False, id="1.5 is no integer"),
    pytest.param(1e300, "integer", True, id="a huge whole float is an integer"),
    pytest.param(7, "integer", True, id="7 is an integer"),
    pytest.param(7, "number", True, id="7 is a number"),
    pytest.param(1.5, "number", True, id="1.5 is a number"),
    pytest.param("7", "number", False, id="the text 7 is no number"),
    pytest.param(None, "null", True, id="None is null"),
    pytest.param(0, "null", False, id="0 is not null"),
    pytest.param("", "string", True, id="empty text is a string"),
    pytest.param([], "array", True, id="a list is an array"),
    pytest.param({}, "array", False, id="a dict is no array"),
    pytest.param({}, "object", True, id="a dict is an object"),
    pytest.param([], "object", False, id="a list is no object"),
]

EQUALITY = [
    pytest.param(1, True, False, id="1 and true"),
    pytest.param(0, False, False, id="0 and false"),
    pytest.param(True, True, True, id="true and true"),
    pytest.param(True, False, False, id="true and false"),
    pytest.param(1, 1.0, True, id="1 and 1.0"),
    pytest.param(0, 0.0, True, id="0 and 0.0"),
    pytest.param(2**70, float(2**70), True, id="a big integer and its float"),
    pytest.param("1", 1, False, id="the text 1 and the number 1"),
    pytest.param(None, False, False, id="null and false"),
    pytest.param(None, 0, False, id="null and 0"),
    pytest.param("", None, False, id="empty text and null"),
    pytest.param("a", "A", False, id="text is case sensitive"),
    pytest.param([1], [True], False, id="arrays holding 1 and true"),
    pytest.param([1, 2], [1.0, 2], True, id="arrays holding 1 and 1.0"),
    pytest.param([1, 2], [2, 1], False, id="array order counts"),
    pytest.param([1], [1, 1], False, id="arrays of different length"),
    pytest.param([], [], True, id="two empty arrays"),
    pytest.param({"a": 1}, {"a": True}, False, id="objects holding 1 and true"),
    pytest.param({"a": 1, "b": 2}, {"b": 2, "a": 1}, True, id="object key order is free"),
    pytest.param({"a": 1}, {"a": 1, "b": 2}, False, id="objects of different keys"),
    pytest.param({"a": {"b": [0]}}, {"a": {"b": [False]}}, False, id="a false deep inside"),
    pytest.param({}, [], False, id="an empty object and an empty array"),
]


NUMBERS = [
    pytest.param(5, 5, id="an int"),
    pytest.param(2.5, 2.5, id="a float"),
    pytest.param(True, None, id="true is no number"),
    pytest.param(False, None, id="false is no number"),
    pytest.param("5", None, id="text is no number"),
    pytest.param(None, None, id="null is no number"),
]

INTEGERS = [
    pytest.param(5, 5, id="an int"),
    pytest.param(2.0, 2, id="2.0 is the integer 2"),
    pytest.param(1e300, int(1e300), id="a huge whole float"),
    pytest.param(2.5, None, id="2.5 is no integer"),
    pytest.param(True, None, id="true is no integer"),
    pytest.param("5", None, id="text is no integer"),
    pytest.param(None, None, id="null is no integer"),
]


class TestTypes:
    @pytest.mark.parametrize(("value", "name", "expected"), TYPES)
    def test_python_values_are_typed_as_json_schema_has_it(
        self, value: object, name: str, expected: bool
    ) -> None:
        assert is_type(value, name) is expected

    def test_an_unknown_type_name_is_refused_with_the_names_there_are(self) -> None:
        listed = re.escape(str(list(TYPE_NAMES)))

        with pytest.raises(ValueError, match=rf"'float' is not a JSON Schema type.*{listed}"):
            is_type(1.5, "float")


class TestEquality:
    @pytest.mark.parametrize(("left", "right", "expected"), EQUALITY)
    def test_values_are_equal_as_json_has_it(
        self, left: object, right: object, expected: bool
    ) -> None:
        assert same_value(left, right) is expected
        assert same_value(right, left) is expected

    @pytest.mark.parametrize(("left", "right", "expected"), EQUALITY)
    def test_the_key_of_two_values_is_one_exactly_when_they_are_equal(
        self, left: object, right: object, expected: bool
    ) -> None:
        assert (value_key(left) == value_key(right)) is expected


class TestAccessors:
    @pytest.mark.parametrize(("value", "expected"), NUMBERS)
    def test_a_number_is_given_back_as_it_is(self, value: object, expected: object) -> None:
        assert number_of(value) == expected
        assert type(number_of(value)) is type(expected)

    @pytest.mark.parametrize(("value", "expected"), INTEGERS)
    def test_an_integer_is_given_back_as_an_int(self, value: object, expected: object) -> None:
        assert integer_of(value) == expected
        assert type(integer_of(value)) is type(expected)
