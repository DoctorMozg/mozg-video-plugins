"""Reading typed members out of a decoded JSON object, and the place an error names."""

from __future__ import annotations

import math
from enum import StrEnum

import pytest
from dramakit.errors import PackageError
from dramakit.fields import Fields


class Colour(StrEnum):
    RED = "red"
    BLUE = "blue"


def fields_of(data: object, path: str = "shots[1]") -> Fields:
    return Fields(data, path)


class TestTheObject:
    @pytest.mark.parametrize("data", [None, [], "text", 4, True])
    def test_something_that_is_not_an_object_is_refused_with_its_place(self, data: object) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\] must be an object"):
            fields_of(data)

    def test_the_root_is_called_the_document(self) -> None:
        with pytest.raises(PackageError, match="the document must be an object, got a list"):
            Fields([], "")

    def test_members_of_the_root_are_named_without_a_prefix(self) -> None:
        with pytest.raises(PackageError, match=r"^family must be text, got a number$"):
            Fields({"family": 4}, "").text("family")

    def test_members_of_an_item_are_named_with_its_place(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.id must be text, got a number$"):
            fields_of({"id": 4}).text("id")

    def test_a_member_nobody_asks_for_is_not_looked_at(self) -> None:
        assert fields_of({"id": "s1", "surprise": object()}).text("id") == "s1"

    def test_has_says_whether_a_member_is_set(self) -> None:
        fields = fields_of({"a": 1, "b": None, "c": 0, "d": ""})

        assert [fields.has(key) for key in "abcde"] == [True, False, True, True, False]

    @pytest.mark.parametrize(
        "data",
        [{}, {"a": None}, {"a": "", "b": [], "c": {}, "d": None}],
        ids=["no member", "a null", "every kind of empty"],
    )
    def test_an_object_that_holds_nothing_is_blank(self, data: dict[str, object]) -> None:
        assert fields_of(data).is_blank() is True

    @pytest.mark.parametrize(
        "data",
        [{"a": 0}, {"a": False}, {"a": "x"}, {"a": [0]}, {"a": {"b": "x"}}, {"a": None, "b": 1}],
        ids=["zero", "false", "text", "a list", "an object", "one member among nulls"],
    )
    def test_an_object_with_any_content_is_not_blank(self, data: dict[str, object]) -> None:
        assert fields_of(data).is_blank() is False


class TestText:
    def test_text_is_read_as_it_is(self) -> None:
        assert fields_of({"id": " s1 "}).text("id") == " s1 "

    def test_a_blank_text_is_still_text(self) -> None:
        assert fields_of({"id": ""}).maybe_text("id") == ""

    @pytest.mark.parametrize("value", [4, 4.5, True, [], {}, ["a"]])
    def test_another_type_is_refused(self, value: object) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.id must be text, got "):
            fields_of({"id": value}).maybe_text("id")

    @pytest.mark.parametrize("data", [{}, {"id": None}])
    def test_an_unset_text_is_none_or_missing(self, data: dict[str, object]) -> None:
        fields = fields_of(data)

        assert fields.maybe_text("id") is None
        with pytest.raises(PackageError, match=r"^shots\[1\]\.id is missing$"):
            fields.text("id")


class TestNumber:
    @pytest.mark.parametrize(("value", "expected"), [(4, 4.0), (4.5, 4.5), (0, 0.0), (-1, -1.0)])
    def test_a_number_is_read_as_a_float(self, value: float, expected: float) -> None:
        number = fields_of({"n": value}).number("n")

        assert (number, type(number)) == (expected, float)

    @pytest.mark.parametrize("value", [True, "4", [], math.nan, math.inf])
    def test_something_that_is_not_a_finite_number_is_refused(self, value: object) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.n must be a number, got "):
            fields_of({"n": value}).maybe_number("n")

    def test_an_unset_number_is_none_or_missing(self) -> None:
        assert fields_of({}).maybe_number("n") is None
        with pytest.raises(PackageError, match="n is missing"):
            fields_of({"n": None}).number("n")


class TestWhole:
    @pytest.mark.parametrize(("value", "expected"), [(4, 4), (0, 0), (4.0, 4), (-2.0, -2)])
    def test_a_whole_number_is_read_as_an_int(self, value: float, expected: int) -> None:
        number = fields_of({"n": value}).whole("n")

        assert (number, type(number)) == (expected, int)

    @pytest.mark.parametrize("value", [4.5, True, "4", [], math.nan])
    def test_anything_else_is_refused(self, value: object) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.n must be a whole number, got "):
            fields_of({"n": value}).maybe_whole("n")

    def test_an_unset_whole_number_is_none_or_missing(self) -> None:
        assert fields_of({"n": None}).maybe_whole("n") is None
        with pytest.raises(PackageError, match="n is missing"):
            fields_of({}).whole("n")


class TestFlag:
    @pytest.mark.parametrize("value", [True, False])
    def test_a_flag_is_read(self, value: bool) -> None:
        assert fields_of({"f": value}).maybe_flag("f") is value

    @pytest.mark.parametrize("value", [0, 1, "true", []])
    def test_only_true_and_false_are_flags(self, value: object) -> None:
        with pytest.raises(PackageError, match="must be true or false"):
            fields_of({"f": value}).maybe_flag("f")

    def test_an_unset_flag_is_none(self) -> None:
        assert fields_of({"f": None}).maybe_flag("f") is None


class TestChoice:
    def test_a_word_of_the_list_is_read_as_its_member(self) -> None:
        assert fields_of({"c": "blue"}).choice("c", Colour) is Colour.BLUE

    def test_another_word_is_refused_with_the_words_that_are_allowed(self) -> None:
        with pytest.raises(PackageError, match=r"c must be one of \['red', 'blue'\], got 'green'"):
            fields_of({"c": "green"}).choice("c", Colour)

    def test_a_case_that_differs_is_another_word(self) -> None:
        with pytest.raises(PackageError, match="got 'Red'"):
            fields_of({"c": "Red"}).maybe_choice("c", Colour)

    def test_a_word_that_is_not_text_is_refused_as_text(self) -> None:
        with pytest.raises(PackageError, match="c must be text, got a number"):
            fields_of({"c": 1}).maybe_choice("c", Colour)

    def test_an_unset_choice_is_none_or_missing(self) -> None:
        assert fields_of({}).maybe_choice("c", Colour) is None
        with pytest.raises(PackageError, match="c is missing"):
            fields_of({}).choice("c", Colour)


class TestChoices:
    def test_each_word_is_read_as_its_member_in_the_order_written(self) -> None:
        assert fields_of({"c": ["blue", "red"]}).choices("c", Colour) == (Colour.BLUE, Colour.RED)

    def test_a_word_written_twice_is_kept_twice_for_the_schema_check_to_name(self) -> None:
        assert fields_of({"c": ["red", "red"]}).choices("c", Colour) == (Colour.RED, Colour.RED)

    @pytest.mark.parametrize("data", [{}, {"c": None}, {"c": []}])
    def test_a_list_that_is_unset_or_empty_is_empty(self, data: dict[str, object]) -> None:
        assert fields_of(data).choices("c", Colour) == ()

    @pytest.mark.parametrize("word", ["green", "Red", "", " red"])
    def test_another_word_is_refused_with_its_index_and_the_words_allowed(self, word: str) -> None:
        with pytest.raises(
            PackageError,
            match=rf"^shots\[1\]\.c\[1\] must be one of \['red', 'blue'\], got {word!r}$",
        ):
            fields_of({"c": ["red", word]}).choices("c", Colour)

    def test_an_item_that_is_no_text_is_refused_with_its_index(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.c\[0\] must be text, got a number$"):
            fields_of({"c": [1]}).choices("c", Colour)

    def test_a_single_word_that_is_no_list_is_refused(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.c must be a list, got text$"):
            fields_of({"c": "red"}).choices("c", Colour)


class TestTexts:
    def test_a_list_of_text_is_read_as_a_tuple(self) -> None:
        assert fields_of({"t": ["a", "b"]}).texts("t") == ("a", "b")

    @pytest.mark.parametrize("data", [{}, {"t": None}, {"t": []}])
    def test_a_list_that_is_unset_or_empty_is_empty(self, data: dict[str, object]) -> None:
        assert fields_of(data).texts("t") == ()

    def test_something_that_is_no_list_is_refused(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.t must be a list, got text"):
            fields_of({"t": "ab"}).texts("t")

    def test_an_item_that_is_no_text_is_refused_with_its_index(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.t\[2\] must be text, got a number"):
            fields_of({"t": ["a", "b", 3]}).texts("t")


class TestNumbers:
    def test_a_list_of_numbers_is_read_as_floats_in_the_order_written(self) -> None:
        assert fields_of({"n": [2, 0.5, 2]}).numbers("n") == (2.0, 0.5, 2.0)

    @pytest.mark.parametrize("data", [{}, {"n": None}, {"n": []}])
    def test_a_list_that_is_unset_or_empty_is_empty(self, data: dict[str, object]) -> None:
        assert fields_of(data).numbers("n") == ()

    def test_something_that_is_no_list_is_refused(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.n must be a list, got a number"):
            fields_of({"n": 4}).numbers("n")

    @pytest.mark.parametrize("value", ["1", True, None, math.inf])
    def test_an_item_that_is_no_finite_number_is_refused_with_its_index(
        self, value: object
    ) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.n\[1\] must be a number, got"):
            fields_of({"n": [1, value]}).numbers("n")


class TestTextMap:
    def test_an_object_of_text_is_read(self) -> None:
        assert dict(fields_of({"m": {"a": "1", "b": "2"}}).text_map("m")) == {"a": "1", "b": "2"}

    @pytest.mark.parametrize("data", [{}, {"m": None}, {"m": {}}])
    def test_an_object_that_is_unset_or_empty_is_empty(self, data: dict[str, object]) -> None:
        assert dict(fields_of(data).text_map("m")) == {}

    def test_the_map_cannot_be_changed(self) -> None:
        with pytest.raises(TypeError):
            fields_of({"m": {"a": "1"}}).text_map("m")["b"] = "2"  # type: ignore[index]

    def test_something_that_is_no_object_is_refused(self) -> None:
        with pytest.raises(PackageError, match="m must be an object, got a list"):
            fields_of({"m": []}).text_map("m")

    def test_a_value_that_is_no_text_is_refused_with_its_key(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.m\.b must be text, got a number"):
            fields_of({"m": {"a": "1", "b": 2}}).text_map("m")


def read_id(fields: Fields) -> str:
    return fields.text("id")


def read_even(fields: Fields) -> int:
    number = fields.whole("n")
    if number % 2:
        raise ValueError(f"{number} is odd")
    return number


class TestObjects:
    def test_each_object_of_a_list_is_read(self) -> None:
        assert fields_of({"xs": [{"id": "a"}, {"id": "b"}]}).items("xs", read_id) == ("a", "b")

    @pytest.mark.parametrize("data", [{}, {"xs": None}, {"xs": []}])
    def test_a_list_that_is_unset_or_empty_is_empty(self, data: dict[str, object]) -> None:
        assert fields_of(data).items("xs", read_id) == ()

    def test_something_that_is_no_list_is_refused(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.xs must be a list, got an object"):
            fields_of({"xs": {}}).items("xs", read_id)

    def test_an_item_that_is_no_object_is_refused_with_its_index(self) -> None:
        with pytest.raises(PackageError, match=r"shots\[1\]\.xs\[1\] must be an object"):
            fields_of({"xs": [{"id": "a"}, "b"]}).items("xs", read_id)

    def test_an_error_inside_an_item_names_the_item(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.xs\[1\]\.id is missing$"):
            fields_of({"xs": [{"id": "a"}, {}]}).items("xs", read_id)

    def test_a_refusal_of_the_reader_becomes_an_error_with_the_place(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.xs\[0\]: 3 is odd$"):
            fields_of({"xs": [{"n": 3}]}).items("xs", read_even)


class TestOneObject:
    def test_an_object_is_read(self) -> None:
        assert fields_of({"x": {"id": "a"}}).maybe_item("x", read_id) == "a"

    @pytest.mark.parametrize("data", [{}, {"x": None}])
    def test_an_unset_object_is_none_or_missing(self, data: dict[str, object]) -> None:
        fields = fields_of(data)

        assert fields.maybe_item("x", read_id) is None
        with pytest.raises(PackageError, match=r"^shots\[1\]\.x is missing$"):
            fields.item("x", read_id)

    def test_something_that_is_no_object_is_refused(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.x must be an object, got text$"):
            fields_of({"x": "a"}).maybe_item("x", read_id)

    def test_a_refusal_of_the_reader_becomes_an_error_with_the_place(self) -> None:
        with pytest.raises(PackageError, match=r"^shots\[1\]\.x: 5 is odd$"):
            fields_of({"x": {"n": 5}}).item("x", read_even)
