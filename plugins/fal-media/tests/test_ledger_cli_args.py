"""The values the money commands read from their command lines, and what they refuse."""

from __future__ import annotations

import argparse

import pytest
from falkit.ledger_cli_args import call_id, day, positive_usd, request_id, usd_amount, words
from falkit.text import MAX_MESSAGE

NOT_AMOUNTS = ["", " ", "abc", "nan", "inf", "-inf", "1e999", "$5", "5 dollars", "0x10"]


class TestDollars:
    @pytest.mark.parametrize(
        ("text", "value"),
        [("5", 5.0), ("0.01", 0.01), (" 7 ", 7.0), ("1e2", 100.0), ("0.000001", 0.000001)],
    )
    def test_a_cap_takes_any_amount_above_zero(self, text: str, value: float) -> None:
        assert positive_usd(text) == value

    @pytest.mark.parametrize("text", ["0", "0.0", "-1", "-0.01", *NOT_AMOUNTS])
    def test_a_cap_refuses_zero_a_loss_and_a_word(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="is not an amount in dollars above 0"):
            positive_usd(text)

    @pytest.mark.parametrize(("text", "value"), [("0", 0.0), ("0.5", 0.5), ("12", 12.0)])
    def test_a_charge_may_be_nothing(self, text: str, value: float) -> None:
        assert usd_amount(text) == value

    @pytest.mark.parametrize("text", ["-1", "-0.000001", *NOT_AMOUNTS])
    def test_a_charge_refuses_a_loss_and_a_word(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="is not an amount in dollars, 0 or"):
            usd_amount(text)

    def test_the_refusal_quotes_what_was_typed(self) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match=r"'ten' is not"):
            positive_usd("ten")


class TestDay:
    @pytest.mark.parametrize("text", ["2026-10-25", " 2026-10-25 ", "2028-02-29", "0001-01-01"])
    def test_a_calendar_day_is_taken(self, text: str) -> None:
        assert day(text) == text.strip()

    @pytest.mark.parametrize(
        "text",
        ["", "yesterday", "20261025", "2026-13-01", "2026-02-30", "2026-10-25T00:00", "26-10-25"],
    )
    def test_anything_else_is_refused_with_the_form_that_is_wanted(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="YYYY-MM-DD"):
            day(text)


class TestCallId:
    @pytest.mark.parametrize("text", ["toolu_1", " toolu_1 ", "toolu_1\n"])
    def test_the_blanks_around_an_id_are_dropped(self, text: str) -> None:
        assert call_id(text) == "toolu_1"

    @pytest.mark.parametrize("text", ["", "   ", "\t\n"])
    def test_an_id_without_a_name_is_refused(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="needs a name"):
            call_id(text)


class TestWords:
    def test_plain_words_pass_as_one_line(self) -> None:
        assert words("not on the\n dashboard") == "not on the dashboard"

    @pytest.mark.parametrize(
        ("text", "kept", "gone"),
        [
            (
                "see https://queue.fal.run/a/requests/1?token=abcdef123456",
                "queue.fal.run/a/requests/1",
                "abcdef123456",
            ),
            ("my key abcdef0123456789xyz was refused", "my key", "abcdef0123456789xyz"),
            (
                "sent Key 11111111-2222-3333-4444-555555555555:abcdef0123456789abcdef0123456789",
                "sent",
                "abcdef0123456789abcdef0123456789",
            ),
        ],
    )
    def test_a_key_or_the_query_of_an_address_is_masked_before_it_can_be_stored(
        self, text: str, kept: str, gone: str
    ) -> None:
        found = words(text)

        assert kept in found
        assert gone not in found

    def test_a_long_remark_is_cut(self) -> None:
        assert len(words("word " * 200)) == MAX_MESSAGE

    @pytest.mark.parametrize("text", ["", "   ", "\n\t"])
    def test_nothing_to_say_is_refused(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="needs words"):
            words(text)


class TestRequestId:
    @pytest.mark.parametrize(
        ("text", "kept"),
        [
            ("req-1", "req-1"),
            (" 019a-bc.d:e_f ", "019a-bc.d:e_f"),
            ("a", "a"),
            ("x" * 200, "x" * 200),
        ],
    )
    def test_an_id_fal_could_have_made_is_taken_without_its_blanks(
        self, text: str, kept: str
    ) -> None:
        assert request_id(text) == kept

    @pytest.mark.parametrize(
        "text", ["", "  ", "has space", "-lead", ".dot", "x" * 201, "ünï", "a/b", "a\nb"]
    )
    def test_anything_else_is_refused_and_quoted(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="is not a request id as fal makes"):
            request_id(text)
