"""Fal's saved price set beside the bundled one, and the question that a big gap asks.
UNTESTED against a real MCP answer: the saved rows are shaped like those of fal's REST page.
"""

from __future__ import annotations

import logging
from datetime import date

import pytest
from fal_hook_docs import SPEECH, TODAY, VIDEO, toy_models
from fal_ledger_docs import FakeClock
from fal_live_docs import ENDPOINT, models_with, save_price
from fal_seen_docs import CLIP, MUSIC
from falkit.estimate import Estimate, Estimator
from falkit.models import Models
from falkit.price_bundled import BundledRate
from falkit.price_compare import (
    Comparison,
    Difference,
    LiveEstimate,
    LivePrices,
    ask_text,
    mismatch_text,
    quoted_text,
)
from falkit.price_units import CHARACTERS, MINUTE, TOKENS, Rate
from falkit.seen_prices import PriceRow, SavedPrice, SavedPrices
from falkit.seen_store import SeenStore

SEEN = date(2026, 10, 24)


@pytest.fixture
def toy(seen_store: SeenStore) -> LivePrices:
    return LivePrices(SavedPrices(seen_store), toy_models())


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


def speech_estimate(text: str = "x" * 1000) -> Estimate:
    return Estimator(toy_models(), today=lambda: TODAY).estimate(SPEECH, {"text": text})


def difference_of(found: Comparison | None) -> Difference:
    assert found is not None
    assert found.difference is not None
    return found.difference


class TestComparing:
    def test_no_saved_price_is_none(self, toy: LivePrices) -> None:
        assert toy.compare(SPEECH) is None

    def test_a_price_over_the_bundled_one_is_compared_in_the_unit_of_fal(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, "1000 characters")

        found = toy.compare(SPEECH)

        assert found is not None
        assert found.endpoint == SPEECH
        assert found.reason == ""
        assert found.saved.day == SEEN
        difference = difference_of(found)
        assert difference.live == Rate(CHARACTERS, 0.12)
        assert difference.bundled.rate == Rate(CHARACTERS, 0.1)
        assert difference.percent == 20.0
        assert difference.above is True

    @pytest.mark.parametrize(
        ("live", "unit", "percent"),
        [
            (0.1, "1000 characters", 0.0),
            (0.08, "1000 characters", -20.0),
            (0.0001, "characters", 0.0),
            (0.00012, "characters", 20.0),
            (0.12, "1k chars", 20.0),
            (0.0, "1000 characters", -100.0),
            (0.10123456, "1000 characters", 1.2346),
        ],
    )
    def test_the_gap_is_a_percent_of_the_bundled_price_to_four_places(
        self, toy: LivePrices, seen_store: SeenStore, live: float, unit: str, percent: float
    ) -> None:
        save_price(seen_store, SPEECH, live, unit)

        assert difference_of(toy.compare(SPEECH)).percent == percent

    @pytest.mark.parametrize(
        ("live", "above"),
        [(0.09, False), (0.1, False), (0.1049, False), (0.105, False), (0.1051, True), (0.2, True)],
    )
    def test_only_a_gap_over_five_percent_is_above(
        self, toy: LivePrices, seen_store: SeenStore, live: float, above: bool
    ) -> None:
        save_price(seen_store, SPEECH, live)

        assert difference_of(toy.compare(SPEECH)).above is above

    def test_music_that_costs_less_than_the_bundled_price_is_below(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, MUSIC, 0.6, "minutes")

        difference = difference_of(LivePrices(SavedPrices(seen_store), shipped).compare(MUSIC))

        assert difference.percent == -25.0
        assert difference.above is False

    def test_the_newest_saved_price_is_the_one_compared(
        self, toy: LivePrices, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        save_price(seen_store, SPEECH, 0.5)
        clock.now += 1
        save_price(seen_store, SPEECH, 0.1)

        assert difference_of(toy.compare(SPEECH)).percent == 0.0


class TestWhichBundledPrice:
    def test_the_rows_an_estimate_read_choose_the_resolution_of_a_video(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")
        prices = LivePrices(SavedPrices(seen_store), shipped)
        facts = shipped.models["seedance-2.5"].facts

        default = difference_of(prices.compare(CLIP))
        low = difference_of(prices.compare(CLIP, [facts["usd_per_second.480p"]]))
        high = difference_of(prices.compare(CLIP, [facts["usd_per_second.1080p"]]))

        assert default.bundled.fact.id == "seedance-2.5:usd_per_second.720p"
        assert (default.percent, low.percent, high.percent) == (-2.2748, -2.5208, -10.6495)
        assert default.live == Rate(TOKENS, 0.0214)

    def test_a_price_per_second_is_set_against_the_ceiling_per_second_of_the_resolution(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, CLIP, 0.5, "second")
        prices = LivePrices(SavedPrices(seen_store), shipped)
        facts = shipped.models["seedance-2.5"].facts

        default = difference_of(prices.compare(CLIP))
        low = difference_of(prices.compare(CLIP, [facts["usd_per_second.480p"]]))
        high = difference_of(prices.compare(CLIP, [facts["usd_per_second.1080p"]]))

        assert default.live == Rate(MINUTE, 30.0)
        assert default.bundled.how == "$0.473 per second at 720p"
        assert (default.percent, low.percent, high.percent) == (5.7082, 126.7574, -57.0447)
        assert (default.above, low.above, high.above) == (True, True, False)

    def test_the_price_that_fal_gave_in_october_is_below_the_ceiling_of_the_data(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, CLIP, 0.0214, "1000 tokens")

        assert (
            difference_of(LivePrices(SavedPrices(seen_store), shipped).compare(CLIP)).above is False
        )

    def test_a_raise_of_a_tenth_in_the_price_of_the_tokens_is_above(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, CLIP, 0.0235, "1000 tokens")

        difference = difference_of(LivePrices(SavedPrices(seen_store), shipped).compare(CLIP))

        assert difference.percent == 7.315
        assert difference.above is True


class TestWhatCannotBeCompared:
    @pytest.mark.parametrize(
        ("unit", "currency", "reason"),
        [
            ("minutes", "USD", "fal quotes per minute and the bundled rule counts per 1000 char"),
            ("megapixels", "USD", "the unit 'megapixels' is not one that can be compared"),
            ("1000 characters", "EUR", "fal quotes it in 'EUR', not in USD"),
        ],
    )
    def test_a_quote_in_another_unit_or_currency_is_kept_with_the_reason(
        self, toy: LivePrices, seen_store: SeenStore, unit: str, currency: str, reason: str
    ) -> None:
        save_price(seen_store, SPEECH, 0.12, unit, currency)

        found = toy.compare(SPEECH)

        assert found is not None
        assert found.difference is None
        assert found.reason.startswith(reason)
        assert found.saved.row.unit_price == 0.12

    def test_a_clip_quoted_in_a_unit_it_is_not_counted_in_is_kept_with_both_units(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, CLIP, 0.5, "image")

        found = LivePrices(SavedPrices(seen_store), shipped).compare(CLIP)

        assert found is not None
        assert found.difference is None
        assert found.reason == (
            "fal quotes per image and the bundled rule counts per 1000 tokens or per minute"
        )

    def test_a_quote_seen_before_the_bundled_row_was_verified_is_passed_over(
        self, seen_store: SeenStore
    ) -> None:
        models = models_with("per_1000_chars", {"usd_per_1000_chars": 0.1}, verified="2026-10-25")
        save_price(seen_store, ENDPOINT, 0.5)

        found = LivePrices(SavedPrices(seen_store), models).compare(ENDPOINT)

        assert found is not None
        assert found.difference is None
        assert found.reason == "seen 2026-10-24, before the bundled row was verified on 2026-10-25"

    def test_a_quote_seen_on_the_day_the_row_was_verified_counts(
        self, seen_store: SeenStore
    ) -> None:
        models = models_with("per_1000_chars", {"usd_per_1000_chars": 0.1}, verified="2026-10-24")
        save_price(seen_store, ENDPOINT, 0.5)

        assert difference_of(LivePrices(SavedPrices(seen_store), models).compare(ENDPOINT)).above

    def test_an_endpoint_the_data_does_not_price_has_a_quote_and_no_difference(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, "vendor/other", 0.5, "image")

        found = toy.compare("vendor/other")

        assert found is not None
        assert found.difference is None
        assert found.reason == "the bundled data has no price rule for this endpoint"

    def test_a_bundled_price_of_zero_has_nothing_to_set_the_quote_against(
        self, seen_store: SeenStore
    ) -> None:
        models = models_with("per_minute", {"usd_per_minute": 0.0})
        save_price(seen_store, ENDPOINT, 0.5, "minutes")

        found = LivePrices(SavedPrices(seen_store), models).compare(ENDPOINT)

        assert found is not None
        assert found.reason == "the bundled price is zero"

    def test_a_price_by_size_and_quality_is_kept_with_the_reason(
        self, seen_store: SeenStore, shipped: Models
    ) -> None:
        save_price(seen_store, "openai/gpt-image-2", 0.2, "image")

        found = LivePrices(SavedPrices(seen_store), shipped).compare("openai/gpt-image-2")

        assert found is not None
        assert found.reason == "the image_table price rule has no single price to compare"


def comparison(percent: float | None, how: str = "", live: float = 0.12) -> Comparison:
    saved = SavedPrice(PriceRow(SPEECH, live, "1000 characters", "USD"), SEEN, "name.json")
    if percent is None:
        return Comparison(SPEECH, saved, None, "no unit")
    bundled = BundledRate(
        Rate(CHARACTERS, 0.1), toy_models().models["toy-speech"].facts["usd_per_1000_chars"], how
    )
    return Comparison(SPEECH, saved, Difference(Rate(CHARACTERS, live), bundled, percent))


class TestTheQuestion:
    def test_a_price_over_the_gap_asks_with_both_figures_the_day_and_the_new_cost(self) -> None:
        assert ask_text(comparison(20.0), 0.126) == (
            "fal's price, seen 2026-10-24, is $0.12 per 1000 characters: 20% above the bundled "
            "$0.10 per 1000 characters. At that price this call may cost up to $0.126."
        )

    def test_the_working_of_the_bundled_figure_is_added_when_there_is_one(self) -> None:
        text = ask_text(comparison(20.0, how="$0.473 per second at 720p"), 1.0)

        assert text is not None
        assert "the bundled $0.10 per 1000 characters ($0.473 per second at 720p). At" in text

    @pytest.mark.parametrize(
        ("percent", "shown"), [(5.01, "5.01"), (6.6667, "6.67"), (12.0, "12"), (7.5, "7.5")]
    )
    def test_the_gap_shows_two_places_at_most(self, percent: float, shown: str) -> None:
        text = ask_text(comparison(percent), 1.0)

        assert text is not None
        assert f": {shown}% above the bundled " in text

    @pytest.mark.parametrize("percent", [None, -20.0, 0.0, 5.0])
    def test_a_price_that_is_not_over_the_gap_asks_nothing(self, percent: float | None) -> None:
        assert ask_text(comparison(percent), 1.0) is None


class TestTheMismatch:
    @pytest.mark.parametrize("percent", [-77.0, -5.01, 5.01, 20.0])
    def test_a_gap_over_the_threshold_in_either_direction_is_a_mismatch(
        self, percent: float
    ) -> None:
        assert mismatch_text(comparison(percent)) is not None

    @pytest.mark.parametrize("percent", [None, -5.0, 0.0, 5.0])
    def test_a_close_or_missing_gap_is_none(self, percent: float | None) -> None:
        assert mismatch_text(comparison(percent)) is None

    def test_a_quote_below_names_both_figures_the_day_and_the_read_date(self) -> None:
        assert mismatch_text(comparison(-50.0, how="$0.16 per second at 1080P")) == (
            "fal quoted $0.12 per 1000 characters on 2026-10-24: 50% below the bundled "
            "$0.10 per 1000 characters ($0.16 per second at 1080P) (read 2026-10-24); "
            "check the vendor page."
        )

    def test_a_quote_below_never_asks(self) -> None:
        assert ask_text(comparison(-50.0), 1.0) is None

    def test_the_quote_line_gives_fals_unit_when_it_was_compared(self) -> None:
        assert quoted_text(comparison(20.0)) == "$0.12 per 1000 characters on 2026-10-24"

    def test_a_quote_that_is_not_compared_shows_fals_own_words(self) -> None:
        assert quoted_text(comparison(None)) == (
            "0.12 USD per 1000 characters on 2026-10-24 (not compared: no unit)"
        )


class TestTheRequestAtFalsPrice:
    def test_a_price_over_the_gap_gives_the_cost_of_that_estimate_and_the_question(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12)

        found = toy.estimate_at_live(speech_estimate())

        assert found is not None
        assert found.worst_case_usd == 0.126
        assert found.question is not None
        assert found.question.endswith("At that price this call may cost up to $0.126.")

    def test_the_cost_follows_the_size_of_the_request(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 0.12)

        found = toy.estimate_at_live(speech_estimate("x" * 5000))

        assert found is not None
        assert found.worst_case_usd == 0.63
        assert found.question is not None
        assert found.question.endswith("may cost up to $0.63.")

    @pytest.mark.parametrize(
        ("live", "worst_case"),
        [
            (0.0, 0.0),
            (0.05, 0.0525),
            (0.09, 0.0945),
            (0.1, 0.105),
            (0.103, 0.10815),
            (0.105, 0.11025),
        ],
    )
    def test_a_price_within_the_gap_is_costed_without_a_question(
        self, toy: LivePrices, seen_store: SeenStore, live: float, worst_case: float
    ) -> None:
        save_price(seen_store, SPEECH, live)

        assert toy.estimate_at_live(speech_estimate()) == LiveEstimate(worst_case, None)

    @pytest.mark.parametrize(("live", "logged"), [(0.12, True), (0.105, False), (0.05, False)])
    def test_only_a_price_over_the_gap_is_logged_as_over_the_bundled_one(
        self,
        toy: LivePrices,
        seen_store: SeenStore,
        caplog: pytest.LogCaptureFixture,
        live: float,
        logged: bool,
    ) -> None:
        save_price(seen_store, SPEECH, live)

        with caplog.at_level(logging.INFO, logger="falkit.price_compare"):
            toy.estimate_at_live(speech_estimate())

        over = f"the live price of {SPEECH} is over the bundled one"
        assert (over in [record.getMessage() for record in caplog.records]) is logged

    def test_no_saved_price_gives_no_estimate(self, toy: LivePrices) -> None:
        assert toy.estimate_at_live(speech_estimate()) is None

    def test_a_price_that_cannot_be_compared_gives_no_estimate(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, SPEECH, 99.0, "megapixels")

        assert toy.estimate_at_live(speech_estimate()) is None

    def test_the_resolution_of_the_estimate_decides_the_bundled_price_of_a_clip(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, VIDEO, 0.0214, "1000 tokens")
        estimator = Estimator(toy_models(), today=lambda: TODAY)

        draft = toy.estimate_at_live(estimator.estimate(VIDEO, {"duration": 4, "draft": True}))
        normal = toy.estimate_at_live(
            estimator.estimate(VIDEO, {"duration": 4, "resolution": "720p"})
        )
        full = toy.estimate_at_live(
            estimator.estimate(VIDEO, {"duration": 4, "resolution": "1080p"})
        )

        assert draft is not None
        assert draft.question is not None
        assert "7.47% above the bundled $0.019912 per 1000 tokens" in draft.question
        assert "($0.20 per second at 480p, as 864x496 frames)" in draft.question
        assert normal is not None
        assert normal.question is None
        assert full is not None
        assert full.question is None

    @pytest.mark.parametrize(
        ("resolution", "asks"), [("480p", True), ("720p", True), ("1080p", False)]
    )
    def test_a_price_per_second_costs_the_seconds_of_the_request_at_that_price(
        self, toy: LivePrices, seen_store: SeenStore, resolution: str, asks: bool
    ) -> None:
        save_price(seen_store, VIDEO, 0.6, "second")
        estimator = Estimator(toy_models(), today=lambda: TODAY)

        found = toy.estimate_at_live(
            estimator.estimate(VIDEO, {"duration": 4, "resolution": resolution})
        )

        assert found is not None
        assert found.worst_case_usd == 2.52
        assert (found.question is not None) is asks

    def test_the_question_of_a_clip_priced_per_second_shows_both_prices_of_a_minute(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, VIDEO, 0.6, "second")
        estimator = Estimator(toy_models(), today=lambda: TODAY)

        found = toy.estimate_at_live(estimator.estimate(VIDEO, {"duration": 4}))

        assert found is not None
        assert found.question == (
            "fal's price, seen 2026-10-24, is $36.00 per minute: 20% above the bundled $30.00 "
            "per minute ($0.50 per second at 720p). At that price this call may cost up to $2.52."
        )

    def test_a_clip_with_video_inputs_keeps_its_discount_at_the_price_of_fal(
        self, toy: LivePrices, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, VIDEO, 0.6, "second")
        estimator = Estimator(toy_models(), today=lambda: TODAY)
        estimate = estimator.estimate(VIDEO, {"duration": 4, "video_urls": ["https://a/b.mp4"]})

        found = toy.estimate_at_live(estimate)

        assert estimate.worst_case_usd == 8.925
        assert found is not None
        assert found.worst_case_usd == 10.71
