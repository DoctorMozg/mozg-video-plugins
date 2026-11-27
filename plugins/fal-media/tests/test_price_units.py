"""Fal's units read into rates that the bundled data can be compared with. UNTESTED against fal:
only "1000 tokens" and "minutes" were ever seen, the other spellings are guesses that fail safe.
"""

from __future__ import annotations

import pytest
from falkit.price_units import (
    AUDIO,
    CHARACTERS,
    IMAGE,
    MINUTE,
    TOKENS,
    NotComparableError,
    Rate,
    live_rate,
)
from falkit.seen_prices import PriceRow


def row(unit: str, price: float = 0.5, currency: str = "USD") -> PriceRow:
    return PriceRow("vendor/model", price, unit, currency)


class TestTheUnitsFalHasUsed:
    def test_a_price_per_1000_tokens_is_kept_as_it_is(self) -> None:
        assert live_rate(row("1000 tokens", 0.0214)) == Rate(TOKENS, 0.0214)

    def test_a_price_per_minutes_is_kept_as_a_price_per_minute(self) -> None:
        assert live_rate(row("minutes", 0.6)) == Rate(MINUTE, 0.6)


class TestScalingToTheSharedUnit:
    @pytest.mark.parametrize(
        ("unit", "per", "expected"),
        [
            ("1000 tokens", TOKENS, 0.5),
            ("1000 token", TOKENS, 0.5),
            ("1,000 tokens", TOKENS, 0.5),
            ("1k tokens", TOKENS, 0.5),
            ("2k tokens", TOKENS, 0.25),
            ("1.5k tokens", TOKENS, 1 / 3),
            ("1m tokens", TOKENS, 0.0005),
            ("tokens", TOKENS, 500.0),
            ("token", TOKENS, 500.0),
            ("minutes", MINUTE, 0.5),
            ("minute", MINUTE, 0.5),
            ("min", MINUTE, 0.5),
            ("mins", MINUTE, 0.5),
            ("1 minute", MINUTE, 0.5),
            ("2 minutes", MINUTE, 0.25),
            ("seconds", MINUTE, 30.0),
            ("sec", MINUTE, 30.0),
            ("60 seconds", MINUTE, 0.5),
            ("120 secs", MINUTE, 0.25),
            ("image", IMAGE, 0.5),
            ("images", IMAGE, 0.5),
            ("audios", AUDIO, 0.5),
            ("audio", AUDIO, 0.5),
            ("characters", CHARACTERS, 500.0),
            ("char", CHARACTERS, 500.0),
            ("1000 characters", CHARACTERS, 0.5),
            ("1k chars", CHARACTERS, 0.5),
        ],
    )
    def test_a_unit_becomes_the_price_of_the_shared_unit(
        self, unit: str, per: str, expected: float
    ) -> None:
        found = live_rate(row(unit))

        assert found.per == per
        assert found.usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        "unit", ["1000 TOKENS", "  1000   tokens  ", "1000\ttokens", "1K Tokens"]
    )
    def test_case_and_spacing_do_not_matter(self, unit: str) -> None:
        assert live_rate(row(unit)) == Rate(TOKENS, 0.5)

    def test_a_price_of_nothing_stays_nothing(self) -> None:
        assert live_rate(row("minutes", 0.0)) == Rate(MINUTE, 0.0)


class TestWhatCannotBeCompared:
    @pytest.mark.parametrize(
        "unit",
        [
            "megapixels",
            "per image",
            "",
            "   ",
            "1000",
            "1e3 tokens",
            "1000tokens",
            "-1 minute",
            "1 1 tokens",
            "tokens per second",
            "hours",
            "s",
            "ss",
            "1g tokens",
            "1. tokens",
            ".5 minutes",
        ],
    )
    def test_a_unit_that_is_unknown_is_refused(self, unit: str) -> None:
        with pytest.raises(NotComparableError, match=r"is not one that can be compared"):
            live_rate(row(unit))

    @pytest.mark.parametrize("unit", ["0 tokens", "0.0 minutes", "1" + "0" * 400 + " tokens"])
    def test_a_unit_that_counts_nothing_or_too_much_is_refused(self, unit: str) -> None:
        with pytest.raises(NotComparableError, match=r"does not count a usable amount"):
            live_rate(row(unit))

    def test_the_refusal_quotes_the_unit_as_fal_wrote_it(self) -> None:
        with pytest.raises(NotComparableError, match=r"the unit 'megapixels' is not one"):
            live_rate(row("megapixels"))

    @pytest.mark.parametrize("currency", ["EUR", "", "US$"])
    def test_a_price_in_another_currency_is_refused(self, currency: str) -> None:
        with pytest.raises(NotComparableError, match=r"not in USD"):
            live_rate(row("minutes", currency=currency))

    def test_the_currency_is_quoted_in_the_refusal(self) -> None:
        with pytest.raises(NotComparableError, match=r"fal quotes it in 'EUR', not in USD"):
            live_rate(row("minutes", currency="EUR"))
