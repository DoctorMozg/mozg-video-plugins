"""Reference videos with a measured length: the seconds that replace the limit in a price."""

from __future__ import annotations

import logging

import pytest
from fal_model_docs import DAY
from fal_price_docs import ENDPOINT, Measured, fact_ids, seedance_facts, toy_model, toy_models
from falkit.estimate import Estimator
from falkit.estimate_core import NoLengths, ReferenceLengths
from falkit.estimate_video import SeedanceRule
from falkit.models import Models

URL = "https://v3.fal.media/files/zebra/a.mp4"
OTHER = "https://v3.fal.media/files/lion/b.mp4"
REFERENCE_TO_VIDEO = "bytedance/seedance-2.5/reference-to-video"
# The toy model: 0.50 a second at 720p, the factor 0.5 and a limit of 30 s on the input videos.
AT_THE_LIMIT = 8.5


def rule_with(lengths: ReferenceLengths | None = None) -> SeedanceRule:
    return SeedanceRule(toy_model("video", "seedance", seedance_facts()), lengths)


def price(rule: SeedanceRule, *videos: object) -> float:
    return rule.quote({"duration": "4", "video_urls": list(videos)}).expected_usd


class TestMeasuredSeconds:
    @pytest.mark.parametrize(
        ("known", "videos", "expected"),
        [
            ({URL: 6.0}, [URL], 2.5),
            ({URL: 6.0, OTHER: 4.0}, [URL, OTHER], 3.5),
            ({URL: 6.0}, [URL, URL], 4.0),
            ({URL: 1.8}, [URL], 1.45),
            ({URL: 30}, [URL], AT_THE_LIMIT),
            ({URL: 0.04}, [URL], 1.01),
        ],
        ids=[
            "one video",
            "two videos",
            "one video twice",
            "the shortest",
            "the longest",
            "a blink",
        ],
    )
    def test_the_seconds_of_every_video_replace_the_limit(
        self, known: dict[str, object], videos: list[str], expected: float
    ) -> None:
        assert price(rule_with(Measured(known)), *videos) == pytest.approx(expected)

    @pytest.mark.parametrize("length", [1.8, 10.0, 29.9, 30.0])
    def test_a_measured_price_is_never_above_the_price_at_the_limit(self, length: float) -> None:
        assert price(rule_with(Measured({URL: length})), URL) <= AT_THE_LIMIT

    def test_the_line_says_that_the_seconds_were_measured(self) -> None:
        quote = rule_with(Measured({URL: 6.0})).quote({"duration": "4", "video_urls": [URL]})

        assert quote.lines[-2:] == (
            "video inputs: 6 s added for them (their length was measured when they were "
            "uploaded), price x 0.5",
            "10 s x $0.50 per second (720p) x 0.5 = $2.50",
        )

    def test_a_measured_price_reads_no_row_about_the_limit(self) -> None:
        measured = rule_with(Measured({URL: 6.0})).quote({"video_urls": [URL], "duration": "4"})
        unknown = rule_with(Measured({})).quote({"video_urls": [URL], "duration": "4"})

        assert "toy:video_reference_seconds" not in fact_ids(measured)
        assert "toy:video_reference_seconds" in fact_ids(unknown)
        assert "toy:video_reference_factor" in fact_ids(measured)

    def test_each_address_is_asked_for_once_in_the_order_of_the_request(self) -> None:
        lengths = Measured({URL: 6.0, OTHER: 4.0})

        price(rule_with(lengths), OTHER, URL)

        assert lengths.asked == [OTHER, URL]


class TestWhatKeepsTheLimit:
    def test_without_any_lengths_the_limit_is_counted(self) -> None:
        assert price(rule_with(), URL) == pytest.approx(AT_THE_LIMIT)
        assert price(rule_with(NoLengths()), URL) == pytest.approx(AT_THE_LIMIT)

    def test_one_video_of_an_unknown_length_puts_every_video_back_at_the_limit(self) -> None:
        assert price(rule_with(Measured({URL: 6.0})), URL, OTHER) == pytest.approx(AT_THE_LIMIT)
        assert price(rule_with(Measured({URL: 6.0})), OTHER, URL) == pytest.approx(AT_THE_LIMIT)

    @pytest.mark.parametrize(
        "entry",
        [{"url": URL}, 5, None, ["a"], True],
        ids=["an object", "a number", "null", "a list", "a bool"],
    )
    def test_an_entry_that_is_no_text_has_no_length_and_is_not_looked_up(
        self, entry: object
    ) -> None:
        lengths = Measured({URL: 6.0})

        assert price(rule_with(lengths), URL, entry) == pytest.approx(AT_THE_LIMIT)
        assert lengths.asked == [URL]

    @pytest.mark.parametrize(
        "length",
        [0, 0.0, -3.0, float("nan"), float("inf"), -float("inf"), True, "6", [6.0], 10**400],
        ids=[
            "zero",
            "zero float",
            "negative",
            "nan",
            "infinity",
            "negative infinity",
            "a bool",
            "text",
            "a list",
            "too big for a float",
        ],
    )
    def test_a_length_that_is_no_positive_number_is_not_believed(
        self, length: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING)

        assert price(rule_with(Measured({URL: length})), URL) == pytest.approx(AT_THE_LIMIT)
        assert "is no length of a reference video" in caplog.text

    def test_a_length_that_is_not_known_is_no_cause_for_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING)

        assert price(rule_with(Measured({})), URL) == pytest.approx(AT_THE_LIMIT)
        assert caplog.text == ""

    def test_a_request_without_video_inputs_asks_for_no_length(self) -> None:
        lengths = Measured({URL: 6.0})
        rule = rule_with(lengths)

        none = rule.quote({"duration": "4"})
        empty = rule.quote({"duration": "4", "video_urls": []})
        null = rule.quote({"duration": "4", "video_urls": None})

        assert [none.expected_usd, empty.expected_usd, null.expected_usd] == [2.0, 2.0, 2.0]
        assert lengths.asked == []


class TestTheEstimatorGivesTheLengthsToItsRules:
    def test_a_measured_video_prices_the_request_and_its_worst_case(self) -> None:
        models = toy_models("video", "seedance", seedance_facts())
        estimator = Estimator(models, lambda: DAY, Measured({URL: 6.0}))

        estimate = estimator.estimate(ENDPOINT, {"duration": "4", "video_urls": [URL]})

        assert estimate.expected_usd == pytest.approx(2.5)
        assert estimate.worst_case_usd == pytest.approx(2.5 * 1.05)

    def test_an_estimator_without_lengths_counts_the_limit(self) -> None:
        models = toy_models("video", "seedance", seedance_facts())

        estimate = Estimator(models, lambda: DAY).estimate(
            ENDPOINT, {"duration": "4", "video_urls": [URL]}
        )

        assert estimate.expected_usd == pytest.approx(AT_THE_LIMIT)

    def test_the_shipped_price_of_a_measured_video_follows_the_page(self) -> None:
        estimator = Estimator(Models.load(), lengths=Measured({URL: 3.04}))

        estimate = estimator.estimate(REFERENCE_TO_VIDEO, {"duration": "4", "video_urls": [URL]})

        # The page counts input and output seconds alike, at 0.473 a second and x 0.6 for videos.
        assert estimate.expected_usd == pytest.approx((4 + 3.04) * 0.473 * 0.6)
