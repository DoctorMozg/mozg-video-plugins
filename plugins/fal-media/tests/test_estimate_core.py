"""What the price rules share: reading request fields, collecting a quote, formatting amounts."""

from __future__ import annotations

import dataclasses
import logging

import pytest
from fal_price_docs import fact_named
from falkit.errors import FalError
from falkit.estimate_core import (
    MAX_COUNT,
    Fields,
    KnownLengths,
    NoLengths,
    Quote,
    QuoteBuilder,
    UnpriceableInputError,
    measured_seconds,
    plain,
    usd,
)
from falkit.models import UnpricedError


class TestUsd:
    @pytest.mark.parametrize(
        ("amount", "shown"),
        [
            (0, "$0.00"),
            (0.8, "$0.80"),
            (12, "$12.00"),
            (100, "$100.00"),
            (1.892, "$1.892"),
            (0.00512, "$0.00512"),
            (9.70596, "$9.70596"),
            (0.1 + 0.2, "$0.30"),
            (0.0000004, "$0.00"),
            (0.0000006, "$0.000001"),
            (1234567.891, "$1234567.891"),
            (0.05, "$0.05"),
            (0.5, "$0.50"),
        ],
        ids=[
            "zero",
            "tenths get a second digit",
            "whole dollars",
            "hundreds keep their zeros",
            "three decimals stay",
            "sub-cent digits stay",
            "five decimals stay",
            "float noise is rounded off",
            "below the last digit",
            "rounds up at the last digit",
            "large",
            "five cents",
            "fifty cents",
        ],
    )
    def test_cents_are_always_shown_and_digits_below_a_cent_are_kept(
        self, amount: float, shown: str
    ) -> None:
        assert usd(amount) == shown


class TestPlain:
    @pytest.mark.parametrize(
        ("number", "shown"),
        [
            (0, "0"),
            (4, "4"),
            (10, "10"),
            (100.0, "100"),
            (34.2, "34.2"),
            (0.5, "0.5"),
            (0.1 + 0.2, "0.3"),
            (1000000, "1000000"),
            (0.6, "0.6"),
            (0.123456, "0.123456"),
            (0.1234567, "0.123457"),
        ],
    )
    def test_a_whole_number_loses_its_decimal_point_and_zeros_inside_it_stay(
        self, number: float, shown: str
    ) -> None:
        assert plain(number) == shown


class TestFieldsValue:
    def test_the_raw_value_is_given_and_a_missing_key_is_none(self) -> None:
        fields = Fields({"a": [1], "b": None})

        assert (fields.value("a"), fields.value("b"), fields.value("c")) == ([1], None, None)


class TestFieldsText:
    @pytest.mark.parametrize(
        ("payload", "wanted"),
        [({"k": "abc"}, "abc"), ({"k": ""}, ""), ({"k": None}, None), ({}, None)],
        ids=["text", "empty text", "null", "absent"],
    )
    def test_a_text_or_nothing_is_given(
        self, payload: dict[str, object], wanted: str | None
    ) -> None:
        assert Fields(payload).text("k") == wanted

    @pytest.mark.parametrize("found", [5, 1.5, True, [], ["a"], {}, {"a": "b"}])
    def test_another_type_cannot_be_priced(self, found: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^k must be a text, got "):
            Fields({"k": found}).text("k")


class TestFieldsFlag:
    @pytest.mark.parametrize(
        ("payload", "wanted"),
        [({"k": True}, True), ({"k": False}, False), ({"k": None}, False), ({}, False)],
        ids=["true", "false", "null", "absent"],
    )
    def test_a_flag_is_false_unless_it_is_true(
        self, payload: dict[str, object], wanted: bool
    ) -> None:
        assert Fields(payload).flag("k") is wanted

    @pytest.mark.parametrize("found", ["true", "yes", 1, 0, 1.0, [], {}, ""])
    def test_a_value_that_is_no_flag_cannot_be_priced(self, found: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^k must be true or false, got "):
            Fields({"k": found}).flag("k")


class TestFieldsCount:
    @pytest.mark.parametrize(
        ("found", "wanted"),
        [
            (1, 1),
            (4, 4),
            ("4", 4),
            ("04", 4),
            ("30", 30),
            (MAX_COUNT, MAX_COUNT),
            (str(MAX_COUNT), MAX_COUNT),
        ],
        ids=[
            "one",
            "number",
            "digits",
            "leading zero",
            "thirty",
            "largest number",
            "largest digits",
        ],
    )
    def test_a_whole_number_is_read_from_a_number_or_from_digits(
        self, found: object, wanted: int
    ) -> None:
        assert Fields({"k": found}).count("k") == wanted

    @pytest.mark.parametrize("payload", [{}, {"k": None}], ids=["absent", "null"])
    def test_a_missing_count_is_none(self, payload: dict[str, object]) -> None:
        assert Fields(payload).count("k") is None

    @pytest.mark.parametrize(
        "found",
        [
            0,
            -1,
            "0",
            "-4",
            "+4",
            4.0,
            4.5,
            "4.5",
            "4.0",
            True,
            False,
            "",
            " 4",
            "4 ",
            "abc",
            "auto",
            "\N{ARABIC-INDIC DIGIT FOUR}",
            [4],
            {"a": 1},
            MAX_COUNT + 1,
            str(MAX_COUNT + 1),
            "10000000",
            10**400,
            "9" * 5000,
        ],
        ids=[
            "zero",
            "negative",
            "zero digits",
            "negative digits",
            "plus sign",
            "float",
            "fraction",
            "fraction digits",
            "float digits",
            "true",
            "false",
            "empty",
            "leading blank",
            "trailing blank",
            "word",
            "auto without allowance",
            "arabic digit",
            "list",
            "object",
            "one above the limit",
            "digits above the limit",
            "eight digits",
            "huge integer",
            "very long digits",
        ],
    )
    def test_anything_else_cannot_be_priced(self, found: object) -> None:
        with pytest.raises(
            UnpriceableInputError, match=r"^k must be a whole number from 1 to 1000000"
        ):
            Fields({"k": found}).count("k")

    @pytest.mark.parametrize(
        "payload", [{"k": "auto"}, {"k": None}, {}], ids=["the word", "null", "absent"]
    )
    def test_the_allowed_word_and_nothing_are_read_as_missing(
        self, payload: dict[str, object]
    ) -> None:
        assert Fields(payload).count("k", word="auto") is None

    @pytest.mark.parametrize("found", ["AUTO", "Auto", " auto", "autos", "manual"])
    def test_only_the_exact_word_is_allowed(self, found: str) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^k must be a whole number"):
            Fields({"k": found}).count("k", word="auto")

    def test_numbers_are_still_read_when_a_word_is_allowed(self) -> None:
        assert Fields({"k": 7}).count("k", word="auto") == 7

    def test_the_message_quotes_a_long_value_cut_short(self) -> None:
        with pytest.raises(UnpriceableInputError) as caught:
            Fields({"k": "x" * 500}).count("k")

        assert str(caught.value).endswith("got '" + "x" * 56 + "...")


class TestFieldsItems:
    @pytest.mark.parametrize(
        ("payload", "wanted"),
        [({"k": [1, "a"]}, [1, "a"]), ({"k": []}, []), ({"k": None}, []), ({}, [])],
        ids=["items", "empty", "null", "absent"],
    )
    def test_a_list_or_nothing_is_given(
        self, payload: dict[str, object], wanted: list[object]
    ) -> None:
        assert Fields(payload).items("k") == wanted

    @pytest.mark.parametrize("found", ["abc", 5, {"a": 1}, True, ("a",)])
    def test_another_type_cannot_be_priced(self, found: object) -> None:
        with pytest.raises(UnpriceableInputError, match=r"^k must be a list, got "):
            Fields({"k": found}).items("k")


class TestQuoteBuilder:
    def test_an_empty_builder_gives_an_empty_quote(self) -> None:
        assert QuoteBuilder().build(0.0) == Quote(0.0, (), (), ())

    def test_lines_and_questions_keep_their_order(self) -> None:
        builder = QuoteBuilder()
        builder.line("first")
        builder.ask("why one")
        builder.line("second")
        builder.ask("why two")

        quote = builder.build(1.5)

        assert (quote.expected_usd, quote.lines, quote.asks) == (
            1.5,
            ("first", "second"),
            ("why one", "why two"),
        )

    def test_a_data_row_read_twice_is_listed_once_in_the_order_it_was_first_read(self) -> None:
        builder = QuoteBuilder()
        builder.use(fact_named("m:b"), fact_named("m:a"))
        builder.use(fact_named("m:b"))

        assert [fact.id for fact in builder.build(0.0).facts] == ["m:b", "m:a"]

    def test_using_no_row_changes_nothing(self) -> None:
        builder = QuoteBuilder()
        builder.use()

        assert builder.build(0.0).facts == ()

    def test_a_built_quote_cannot_be_changed(self) -> None:
        quote = QuoteBuilder().build(2.0)

        with pytest.raises(dataclasses.FrozenInstanceError):
            quote.expected_usd = 3.0  # type: ignore[misc]
        assert isinstance(quote.lines, tuple)
        assert isinstance(quote.facts, tuple)
        assert isinstance(quote.asks, tuple)

    def test_a_quote_does_not_follow_later_changes_of_the_builder(self) -> None:
        builder = QuoteBuilder()
        builder.line("early")
        quote = builder.build(1.0)

        builder.line("late")

        assert quote.lines == ("early",)


class TestErrors:
    def test_an_unpriceable_input_is_an_unpriced_request_and_an_error_of_the_plugin(self) -> None:
        assert issubclass(UnpriceableInputError, UnpricedError)
        assert issubclass(UnpriceableInputError, FalError)

    def test_the_largest_count_is_one_million(self) -> None:
        assert MAX_COUNT == 1_000_000


class TestKnownLengths:
    def test_an_address_the_caller_measured_has_its_length(self) -> None:
        lengths = KnownLengths({"@file:a.mp4": 12.5})

        assert lengths.seconds_of("@file:a.mp4") == 12.5

    def test_an_address_nobody_measured_has_none(self) -> None:
        assert KnownLengths({"@file:a.mp4": 12.5}).seconds_of("@file:b.mp4") is None

    def test_the_mapping_given_is_copied(self) -> None:
        known = {"@file:a.mp4": 12.5}
        lengths = KnownLengths(known)

        known["@file:a.mp4"] = 99.0

        assert lengths.seconds_of("@file:a.mp4") == 12.5


class TestMeasuredSeconds:
    def test_a_positive_length_is_given_back(self) -> None:
        assert measured_seconds(KnownLengths({"u": 6.0}), "u", "clip") == 6.0

    def test_an_unknown_length_is_none(self) -> None:
        assert measured_seconds(NoLengths(), "u", "clip") is None

    @pytest.mark.parametrize("junk", [0, -1, float("inf"), float("nan"), True, "6", [6]])
    def test_a_length_that_is_no_positive_number_is_none_and_logged(
        self, junk: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_core")

        found = measured_seconds(KnownLengths({"u": junk}), "u", "source video")  # type: ignore[dict-item]

        assert found is None
        assert [record.getMessage() for record in caplog.records] == [
            f"a length of {junk!r} s is no length of a source video"
        ]
