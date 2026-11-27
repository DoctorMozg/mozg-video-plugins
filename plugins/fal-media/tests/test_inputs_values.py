"""The JSON values of the input check: what type a value has, when two are equal, how one reads."""

from __future__ import annotations

from collections.abc import Sequence
from types import MappingProxyType

import pytest
from falkit.inputs_values import (
    JSON_TYPES,
    LISTED_VALUES,
    MIN_RUN,
    distinct,
    json_equal,
    json_types,
    shown,
    type_matches,
    type_words,
    values_text,
)
from falkit.text import QUOTE_LIMIT

# The digits 3 to 8 of the Arabic-Indic script: Python reads them as numbers, JSON does not.
ARABIC_THREE = 0x0663


class Odd:
    """A value JSON has no spelling for, whose text is known."""

    def __repr__(self) -> str:
        return "Odd()"


class Name(str):
    """A text that is a subclass of str, as an enum of texts gives."""


def cycle() -> list[object]:
    loop: list[object] = []
    loop.append(loop)
    return loop


def strings(low: int, high: int) -> list[str]:
    return [str(number) for number in range(low, high + 1)]


class TestJsonTypes:
    @pytest.mark.parametrize(
        ("value", "types"),
        [
            (None, ("null",)),
            (True, ("boolean",)),
            (False, ("boolean",)),
            ("", ("string",)),
            ("text", ("string",)),
            ({}, ("object",)),
            (MappingProxyType({"a": 1}), ("object",)),
            ([], ("array",)),
            ((1, 2), ("array",)),
            (0, ("integer", "number")),
            (-7, ("integer", "number")),
            (5.0, ("integer", "number")),
            (-0.0, ("integer", "number")),
            (1e300, ("integer", "number")),
            (10**400, ("integer", "number")),
            (5.5, ("number",)),
            (-0.1, ("number",)),
        ],
    )
    def test_a_value_has_the_types_json_schema_gives_it(
        self, value: object, types: tuple[str, ...]
    ) -> None:
        assert json_types(value) == types

    @pytest.mark.parametrize(
        "value", [float("nan"), float("inf"), float("-inf"), b"bytes", object(), {1, 2}, 1 + 2j]
    )
    def test_a_value_json_cannot_hold_has_no_type(self, value: object) -> None:
        assert json_types(value) == ()

    def test_every_type_a_value_can_have_is_one_the_words_know(self) -> None:
        samples: list[object] = [None, True, "a", {}, [], 1, 1.5]

        assert {name for sample in samples for name in json_types(sample)} <= set(JSON_TYPES)

    def test_the_seven_types_of_json_are_known(self) -> None:
        assert sorted(JSON_TYPES) == [
            "array",
            "boolean",
            "integer",
            "null",
            "number",
            "object",
            "string",
        ]


class TestTypeMatches:
    @pytest.mark.parametrize(
        ("value", "name"),
        [(5, "integer"), (5, "number"), (5.0, "integer"), (5.5, "number"), ("a", "string")],
    )
    def test_a_value_matches_a_type_it_has(self, value: object, name: str) -> None:
        assert type_matches(value, name) is True

    @pytest.mark.parametrize(
        ("value", "name"),
        [
            (5.5, "integer"),
            (True, "integer"),
            (True, "number"),
            (1, "boolean"),
            (0, "boolean"),
            ("5", "integer"),
            (None, "string"),
            ([], "object"),
            ({}, "array"),
        ],
    )
    def test_a_value_does_not_match_a_type_it_lacks(self, value: object, name: str) -> None:
        assert type_matches(value, name) is False

    @pytest.mark.parametrize("name", ["date", "str", "", "String", "any"])
    def test_a_type_name_json_does_not_have_matches_nothing(self, name: str) -> None:
        assert type_matches("text", name) is False


class TestJsonEqual:
    @pytest.mark.parametrize(
        ("left", "right"),
        [
            (1, 1.0),
            (1.0, 1),
            (0, -0.0),
            ("a", "a"),
            ("", ""),
            (Name("a"), "a"),
            (None, None),
            (True, True),
            (False, False),
            ([1, 2], [1, 2]),
            ([1, 2], (1, 2)),
            ([], []),
            ({"a": 1}, {"a": 1.0}),
            ({"a": 1, "b": 2}, {"b": 2, "a": 1}),
            ({"a": [1, {"b": None}]}, {"a": [1.0, {"b": None}]}),
            (10**400, 10**400),
        ],
    )
    def test_values_that_mean_the_same_are_equal(self, left: object, right: object) -> None:
        assert json_equal(left, right) is True

    @pytest.mark.parametrize(
        ("left", "right"),
        [
            (True, 1),
            (1, True),
            (False, 0),
            (0, False),
            (True, False),
            (True, "true"),
            (None, 0),
            (None, False),
            (None, ""),
            ("1", 1),
            ("a", "A"),
            (1, 2),
            (1.5, 1),
            ([1, 2], [2, 1]),
            ([1], [1, 2]),
            ([True], [1]),
            ([], {}),
            ({"a": 1}, {"b": 1}),
            ({"a": 1}, {"a": 1, "b": 2}),
            ({"a": 1, "b": 2}, {"a": 1}),
            ({"a": True}, {"a": 1}),
            (float("nan"), float("nan")),
            (10**400, 10**400 + 1),
        ],
    )
    def test_values_that_differ_are_not_equal(self, left: object, right: object) -> None:
        assert json_equal(left, right) is False


class TestDistinct:
    @pytest.mark.parametrize(
        ("values", "kept"),
        [
            ([], ()),
            (["a"], ("a",)),
            (["a", "b", "a", "c", "b"], ("a", "b", "c")),
            ([3, 1, 3, 2, 1], (3, 1, 2)),
            ([None, None, None], (None,)),
            ([1, 1.0, 2.5, 2.5], (1, 2.5)),
            ([[1, 2], [1, 2.0], [2, 1]], ([1, 2], [2, 1])),
            ([{"a": 1, "b": 2}, {"b": 2, "a": 1.0}], ({"a": 1, "b": 2},)),
        ],
    )
    def test_a_repeat_is_dropped_and_the_first_of_each_is_kept_in_order(
        self, values: list[object], kept: tuple[object, ...]
    ) -> None:
        assert distinct(values) == kept

    @pytest.mark.parametrize(
        "values",
        [
            [True, 1],
            [False, 0],
            [1, "1"],
            [None, 0, "", False],
            [[True], [1]],
            [{"a": True}, {"a": 1}],
        ],
    )
    def test_values_that_only_look_alike_stay_apart(self, values: list[object]) -> None:
        assert distinct(values) == tuple(values)

    def test_any_iterable_is_read_once(self) -> None:
        assert distinct(value for value in ("x", "y", "x")) == ("x", "y")

    def test_the_first_of_two_equal_values_is_the_one_kept(self) -> None:
        kept = distinct([2.0, 2])

        assert [type(value) for value in kept] == [float]


class TestShown:
    @pytest.mark.parametrize(
        ("value", "text"),
        [
            (None, "null"),
            (True, "true"),
            (False, "false"),
            (5, "5"),
            (5.5, "5.5"),
            (5.0, "5.0"),
            ("7", '"7"'),
            ("", '""'),
            ("é и 猫", '"é и 猫"'),
            ([1, "a", None], '[1, "a", null]'),
            ({"k": [True]}, '{"k": [true]}'),
            ({}, "{}"),
        ],
    )
    def test_a_value_is_shown_as_the_json_that_wrote_it(self, value: object, text: str) -> None:
        assert shown(value) == text

    def test_a_long_value_is_cut_with_three_dots(self) -> None:
        text = shown("x" * 500)

        assert (len(text), text.endswith("...")) == (QUOTE_LIMIT, True)

    def test_a_value_just_inside_the_limit_is_shown_whole(self) -> None:
        text = shown("x" * (QUOTE_LIMIT - 2))

        assert text == '"' + "x" * (QUOTE_LIMIT - 2) + '"'

    def test_a_line_break_in_a_text_cannot_break_the_message_line(self) -> None:
        assert "\n" not in shown("a\nb\r\nc")

    def test_a_value_json_has_no_spelling_for_is_shown_by_its_repr(self) -> None:
        assert shown([Odd()]) == '["Odd()"]'

    def test_a_value_that_contains_itself_is_still_shown(self) -> None:
        assert shown(cycle()) == "[[...]]"

    def test_a_table_with_a_key_json_cannot_spell_is_still_shown(self) -> None:
        assert shown({(1, 2): 3}) == "{(1, 2): 3}"


class TestTypeWords:
    @pytest.mark.parametrize(
        ("names", "words"),
        [
            (["object"], "an object"),
            (["array"], "an array"),
            (["string"], "a string"),
            (["integer"], "an integer"),
            (["number"], "a number"),
            (["boolean"], "true or false"),
            (["null"], "null"),
            (["string", "null"], "a string or null"),
            (["object", "string"], "an object or a string"),
            (["integer", "number", "null"], "an integer or a number or null"),
        ],
    )
    def test_each_type_reads_as_a_phrase(self, names: Sequence[str], words: str) -> None:
        assert type_words(names) == words

    def test_a_type_named_twice_is_named_once(self) -> None:
        assert type_words(["string", "null", "string"]) == "a string or null"

    def test_a_type_json_does_not_have_is_quoted(self) -> None:
        assert type_words(["date", "null"]) == "'date' or null"

    def test_no_type_reads_as_nothing(self) -> None:
        assert type_words([]) == ""


class TestValuesText:
    def test_a_few_values_are_listed_in_order_as_json(self) -> None:
        assert values_text(["1K", "2K", "4K"]) == '"1K", "2K", "4K"'

    def test_numbers_and_null_are_shown_as_json(self) -> None:
        assert values_text([1, 2.5, None, True]) == "1, 2.5, null, true"

    def test_one_value_is_just_that_value(self) -> None:
        assert values_text(["high"]) == '"high"'

    def test_whole_numbers_in_a_row_are_cut_to_their_ends(self) -> None:
        assert values_text(list(range(4, 31))) == "4, 5, ..., 30"

    def test_whole_numbers_written_as_text_are_cut_the_same_way(self) -> None:
        assert values_text(["auto", *strings(4, 30)]) == '"auto", "4", "5", ..., "30"'

    def test_a_run_one_short_of_the_minimum_is_listed_whole(self) -> None:
        run = list(range(1, MIN_RUN))

        assert values_text(run) == ", ".join(str(number) for number in run)

    def test_a_run_of_the_minimum_length_is_cut(self) -> None:
        assert values_text(list(range(1, MIN_RUN + 1))) == f"1, 2, ..., {MIN_RUN}"

    def test_a_run_may_start_anywhere_and_come_between_other_values(self) -> None:
        values = ["a", *strings(10, 20), "z"]

        assert values_text(values) == '"a", "10", "11", ..., "20", "z"'

    def test_two_runs_are_cut_one_at_a_time(self) -> None:
        values = [*range(1, 8), *range(20, 27)]

        assert values_text(values) == "1, 2, ..., 7, 20, 21, ..., 26"

    def test_negative_whole_numbers_are_a_run_too(self) -> None:
        assert values_text([-3, -2, -1, 0, 1, 2]) == "-3, -2, ..., 2"

    def test_negative_whole_numbers_written_as_text_are_a_run_too(self) -> None:
        assert values_text(["-3", "-2", "-1", "0", "1", "2"]) == '"-3", "-2", ..., "2"'

    def test_minus_zero_is_not_a_whole_number_in_a_run(self) -> None:
        assert values_text(["-0", "1", "2", "3", "4", "5"]) == '"-0", "1", "2", ..., "5"'

    def test_numbers_with_a_gap_are_not_one_run(self) -> None:
        assert values_text([1, 2, 3, 4, 6, 7, 8, 9]) == "1, 2, 3, 4, 6, 7, 8, 9"

    def test_numbers_that_do_not_rise_by_one_are_not_a_run(self) -> None:
        assert values_text([5, 4, 3, 2, 1]) == "5, 4, 3, 2, 1"

    def test_numbers_and_texts_are_not_one_run(self) -> None:
        values = [1, "2", 3, "4", 5, "6"]

        assert values_text(values) == '1, "2", 3, "4", 5, "6"'

    @pytest.mark.parametrize(
        "values",
        [
            ["01", "02", "03", "04", "05", "06"],
            ["+1", "+2", "+3", "+4", "+5", "+6"],
            ["a1", "a2", "a3", "a4", "a5", "a6"],
            ["1" + chr(ARABIC_THREE + offset) for offset in range(6)],
            ["1.0", "2.0", "3.0", "4.0", "5.0", "6.0"],
            [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            [False, True, 2, 3, 4, 5],
        ],
        ids=[
            "leading zero",
            "plus sign",
            "letters",
            "arabic digits",
            "decimal texts",
            "decimals",
            "booleans",
        ],
    )
    def test_values_that_are_not_plain_whole_numbers_are_never_cut_to_a_run(
        self, values: Sequence[object]
    ) -> None:
        assert "..." not in values_text(values)

    def test_the_list_is_cut_after_the_limit_with_the_count_of_all(self) -> None:
        values = [f"v{number}" for number in range(LISTED_VALUES + 3)]
        last_shown = f'"v{LISTED_VALUES - 1}"'

        assert values_text(values).endswith(f"{last_shown}, ... ({LISTED_VALUES + 3} in all)")

    def test_a_list_of_exactly_the_limit_is_shown_whole(self) -> None:
        values = [f"v{number}" for number in range(LISTED_VALUES)]

        assert "in all" not in values_text(values)

    def test_a_list_one_past_the_limit_is_cut(self) -> None:
        values = [f"v{number}" for number in range(LISTED_VALUES + 1)]

        assert values_text(values).endswith(f"... ({LISTED_VALUES + 1} in all)")

    def test_the_count_is_of_the_values_not_of_the_cut_entries(self) -> None:
        values = [*strings(1, 40), *(f"v{number}" for number in range(LISTED_VALUES))]

        assert values_text(values).endswith(f"... ({40 + LISTED_VALUES} in all)")

    def test_a_long_value_is_cut_inside_the_list(self) -> None:
        assert len(values_text(["x" * 500, "y"])) < 100

    def test_no_values_make_no_text(self) -> None:
        assert values_text([]) == ""

    def test_a_longer_limit_shows_a_list_the_default_would_cut(self) -> None:
        values = [f"v{number}" for number in range(LISTED_VALUES + 5)]

        assert "in all" in values_text(values)
        assert "in all" not in values_text(values, limit=LISTED_VALUES + 5)

    def test_a_shorter_limit_cuts_after_that_many_entries(self) -> None:
        assert values_text(["a", "b", "c", "d"], limit=2) == '"a", "b", ... (4 in all)'

    def test_a_limit_of_one_keeps_the_first_entry(self) -> None:
        assert values_text(["a", "b"], limit=1) == '"a", ... (2 in all)'

    def test_the_limit_counts_entries_as_shown_so_the_dots_of_a_run_count_too(self) -> None:
        values = [*strings(4, 30), "x"]

        assert values_text(values, limit=4) == '"4", "5", ..., "30", ... (28 in all)'
        assert values_text(values, limit=5) == '"4", "5", ..., "30", "x"'

    @pytest.mark.parametrize("limit", [0, -1, 1.5, "3", None, True])
    def test_a_limit_that_is_no_whole_number_of_one_or_more_is_refused(self, limit: object) -> None:
        with pytest.raises(ValueError, match="limit must be a whole number of 1 or more"):
            values_text(["a"], limit=limit)  # type: ignore[arg-type]
