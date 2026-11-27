"""The H3 Max Recast price rule: the seconds of the source video at the rate of the resolution."""

from __future__ import annotations

import logging
from datetime import date

import pytest
from fal_price_docs import Measured, fact_ids, recast_facts, toy_model
from falkit.estimate import Estimator
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_recast import RecastRule
from falkit.models import ModelDataError, Models

SOURCE = "https://v3.fal.media/files/zebra/take.mp4"
OTHER = "https://v3.fal.media/files/lion/other.mp4"
PHOTO = "https://v3.fal.media/files/lion/face.jpg"
ENDPOINT = "minimax/h3-max/recast"
DAY = date(2026, 11, 1)


def build_rule(
    facts: dict[str, object] | None = None, known: dict[str, object] | None = None
) -> RecastRule:
    model = toy_model("video", "recast", recast_facts() if facts is None else facts)
    return RecastRule(model, None if known is None else Measured(known))


def request(video: str | None = SOURCE, **fields: object) -> dict[str, object]:
    return {"video_url": video, "reference_image_urls": [PHOTO], **fields}


def facts_with(**changes: object) -> dict[str, object]:
    return recast_facts() | changes


def facts_without(name: str) -> dict[str, object]:
    facts = recast_facts()
    del facts[name]
    return facts


class TestPrice:
    @pytest.mark.parametrize(
        ("seconds", "resolution", "expected"),
        [
            (5, "768P", 1.5),
            (5, "1080P", 2.25),
            (10, "768P", 3.0),
            (10, "1080P", 4.5),
            (12.5, "1080P", 5.625),
            (5.01, "768P", 1.503),
            (29.99, "1080P", 13.4955),
            (30, "768P", 9.0),
            (30, "1080P", 13.5),
        ],
    )
    def test_the_seconds_of_the_source_are_priced_at_the_rate_of_the_resolution(
        self, seconds: float, resolution: str, expected: float
    ) -> None:
        rule = build_rule(known={SOURCE: seconds})

        assert rule.quote(request(resolution=resolution)).expected_usd == pytest.approx(expected)

    def test_the_two_resolutions_are_not_swapped(self) -> None:
        rule = build_rule(known={SOURCE: 10})

        cheap = rule.quote(request(resolution="768P")).expected_usd
        dear = rule.quote(request(resolution="1080P")).expected_usd

        assert cheap == pytest.approx(3.0)
        assert dear == pytest.approx(4.5)

    def test_a_request_with_no_resolution_costs_the_default_one(self) -> None:
        rule = build_rule(known={SOURCE: 10})

        assert rule.quote(request()).expected_usd == pytest.approx(4.5)
        assert rule.quote(request(resolution=None)).expected_usd == pytest.approx(4.5)

    def test_the_default_resolution_comes_from_the_data(self) -> None:
        rule = build_rule(facts_with(default_resolution="768P"), known={SOURCE: 10})

        assert rule.quote(request()).expected_usd == pytest.approx(3.0)

    def test_the_rates_come_from_the_data(self) -> None:
        rates = {"usd_per_second.768P": 0.5, "usd_per_second.1080P": 0.7}
        rule = build_rule(facts_with(**rates), known={SOURCE: 10})

        assert rule.quote(request(resolution="768P")).expected_usd == pytest.approx(5.0)
        assert rule.quote(request(resolution="1080P")).expected_usd == pytest.approx(7.0)

    def test_the_output_is_counted_as_long_as_the_factor_of_the_data_says(self) -> None:
        rule = build_rule(facts_with(output_seconds_per_source_second=2), known={SOURCE: 10})

        assert rule.quote(request(resolution="768P")).expected_usd == pytest.approx(6.0)

    def test_the_length_comes_from_the_source_video_and_not_from_the_photos(self) -> None:
        rule = build_rule(known={SOURCE: 8, PHOTO: 25, OTHER: 20})

        quote = rule.quote(request(resolution="768P", reference_image_urls=[PHOTO, OTHER]))

        assert quote.expected_usd == pytest.approx(2.4)

    def test_the_other_fields_do_not_change_the_price(self) -> None:
        rule = build_rule(known={SOURCE: 10})
        plain = rule.quote(request(resolution="768P")).expected_usd

        busy = rule.quote(
            request(
                resolution="768P",
                prompt="keep the coat",
                seed=7,
                enhance_realism=True,
                enable_safety_checker=True,
            )
        )

        assert busy.expected_usd == plain

    def test_the_payload_is_not_changed(self) -> None:
        payload = request(resolution="768P")

        build_rule(known={SOURCE: 10}).quote(payload)

        assert payload == request(resolution="768P")


class TestUnknownLength:
    def test_the_longest_source_the_model_takes_is_counted(self) -> None:
        rule = build_rule()

        assert rule.quote(request(resolution="768P")).expected_usd == pytest.approx(9.0)
        assert rule.quote(request(resolution="1080P")).expected_usd == pytest.approx(13.5)

    def test_a_source_nobody_measured_is_counted_at_the_limit_of_the_data(self) -> None:
        rule = build_rule(facts_with(source_max_seconds=20), known={OTHER: 5})

        assert rule.quote(request(resolution="768P")).expected_usd == pytest.approx(6.0)

    def test_a_request_with_no_source_video_is_counted_at_the_limit(self) -> None:
        assert build_rule().quote(request(None, resolution="768P")).expected_usd == pytest.approx(
            9.0
        )

    def test_the_line_says_why_the_limit_is_counted(self) -> None:
        quote = build_rule().quote(request(resolution="768P"))

        assert quote.lines == (
            "the length of the source video is not known beforehand, "
            "so the limit of 30 s is counted",
            "30 s x $0.30 per second (768P) = $9.00",
        )

    @pytest.mark.parametrize("junk", [0, -3, "12", float("nan"), True, [10]])
    def test_a_length_that_is_no_positive_number_is_not_trusted(self, junk: object) -> None:
        rule = build_rule(known={SOURCE: junk})

        assert rule.quote(request(resolution="768P")).expected_usd == pytest.approx(9.0)

    def test_a_length_that_is_not_trusted_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_core")

        build_rule(known={SOURCE: -3}).quote(request(resolution="768P"))

        assert [record.getMessage() for record in caplog.records] == [
            "a length of -3 s is no length of a source video"
        ]


class TestSourceWindow:
    @pytest.mark.parametrize("seconds", [4.99, 4, 0.5, 30.01, 31, 120])
    def test_a_source_outside_five_to_thirty_seconds_cannot_be_priced(self, seconds: float) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the model takes 5 to 30 s"):
            build_rule(known={SOURCE: seconds}).quote(request())

    @pytest.mark.parametrize("seconds", [5, 5.0, 5.01, 29.99, 30, 30.0])
    def test_the_ends_of_the_window_are_inside_it(self, seconds: float) -> None:
        quote = build_rule(known={SOURCE: seconds}).quote(request(resolution="768P"))

        assert quote.expected_usd == pytest.approx(seconds * 0.3)

    def test_the_refusal_names_the_length(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"the source video lasts 4\.99 s"):
            build_rule(known={SOURCE: 4.99}).quote(request())

    def test_the_window_comes_from_the_data(self) -> None:
        rule = build_rule(
            facts_with(source_min_seconds=8, source_max_seconds=12), known={SOURCE: 7}
        )

        with pytest.raises(UnpriceableInputError, match=r"the model takes 8 to 12 s"):
            rule.quote(request())

    def test_a_source_outside_the_window_is_logged_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_recast")

        with pytest.raises(UnpriceableInputError):
            build_rule(known={SOURCE: 31}).quote(request())

        assert [record.getMessage() for record in caplog.records] == [
            "no recast price for a source of 31 s"
        ]


class TestResolution:
    @pytest.mark.parametrize("resolution", ["480P", "4K", "1080p", "768p", "", " 768P", "auto"])
    def test_a_resolution_without_a_rate_cannot_be_priced(self, resolution: str) -> None:
        with pytest.raises(
            UnpriceableInputError, match="has no price; the priced ones are 768P, 1080P"
        ) as caught:
            build_rule(known={SOURCE: 10}).quote(request(resolution=resolution))

        assert str(caught.value).startswith(f"resolution {resolution!r} has no price")

    def test_a_resolution_that_is_not_text_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match="resolution"):
            build_rule(known={SOURCE: 10}).quote(request(resolution=1080))

    def test_a_resolution_without_a_rate_is_logged_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.estimate_recast")

        with pytest.raises(UnpriceableInputError):
            build_rule(known={SOURCE: 10}).quote(request(resolution="4K"))

        assert [record.getMessage() for record in caplog.records] == [
            "no recast rate for the resolution '4K'"
        ]


class TestWorking:
    def test_a_measured_request_shows_the_length_and_the_sum(self) -> None:
        quote = build_rule(known={SOURCE: 12.5}).quote(request(resolution="1080P"))

        assert quote.lines == (
            "source video: 12.5 s, measured",
            "12.5 s x $0.45 per second (1080P) = $5.625",
        )

    def test_a_request_with_no_resolution_says_that_the_default_was_used(self) -> None:
        quote = build_rule(known={SOURCE: 10}).quote(request())

        assert quote.lines == (
            "resolution 1080P (not given)",
            "source video: 10 s, measured",
            "10 s x $0.45 per second (1080P) = $4.50",
        )

    def test_the_rows_read_are_the_rate_of_the_resolution_and_the_window(self) -> None:
        quote = build_rule(known={SOURCE: 10}).quote(request(resolution="768P"))

        assert fact_ids(quote) == [
            "toy:output_seconds_per_source_second",
            "toy:source_max_seconds",
            "toy:source_min_seconds",
            "toy:usd_per_second.768P",
        ]

    def test_the_limit_is_among_the_rows_read_when_it_is_counted(self) -> None:
        quote = build_rule().quote(request(resolution="768P"))

        assert "toy:source_max_seconds" in fact_ids(quote)
        assert "toy:usd_per_second.1080P" not in fact_ids(quote)


class TestBrokenData:
    @pytest.mark.parametrize(
        "name",
        [
            "default_resolution",
            "output_seconds_per_source_second",
            "source_min_seconds",
            "source_max_seconds",
        ],
    )
    def test_a_missing_row_is_refused_when_the_rules_are_built(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=name):
            build_rule(facts_without(name))

    def test_a_default_resolution_with_no_rate_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match="which has no rate"):
            build_rule(facts_with(default_resolution="480P"))

    def test_a_factor_of_zero_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match="must be above 0"):
            build_rule(facts_with(output_seconds_per_source_second=0))

    def test_a_window_that_ends_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ModelDataError, match="ends before it starts"):
            build_rule(facts_with(source_min_seconds=30, source_max_seconds=5))


class TestShippedData:
    """The numbers of the page, read through the data file the plugin ships."""

    @pytest.fixture(scope="class")
    def estimator(self) -> Estimator:
        return Estimator(Models.load(), lambda: DAY)

    @pytest.mark.parametrize(
        ("resolution", "per_second"), [("768P", 0.30), ("1080P", 0.45)], ids=["768P", "1080P"]
    )
    def test_a_second_costs_what_the_page_says(
        self, estimator: Estimator, resolution: str, per_second: float
    ) -> None:
        for_five = estimator.estimate(ENDPOINT, request(resolution=resolution))

        assert for_five.expected_usd == pytest.approx(30 * per_second)

    def test_a_request_with_no_resolution_costs_the_dear_default(
        self, estimator: Estimator
    ) -> None:
        assert estimator.estimate(ENDPOINT, request()).expected_usd == pytest.approx(13.5)

    def test_the_worst_case_is_the_expected_price_with_the_margin(
        self, estimator: Estimator
    ) -> None:
        estimate = estimator.estimate(ENDPOINT, request(resolution="768P"))

        assert estimate.worst_case_usd == pytest.approx(9.0 * 1.05)

    def test_the_length_measured_at_upload_sets_the_price(self) -> None:
        models = Models.load()
        estimator = Estimator(models, lambda: DAY, Measured({SOURCE: 8}))

        estimate = estimator.estimate(ENDPOINT, request(resolution="1080P"))

        assert estimate.expected_usd == pytest.approx(3.6)

    def test_the_rows_are_fresh_on_the_day_they_were_checked(self, estimator: Estimator) -> None:
        assert estimator.estimate(ENDPOINT, request()).stale == ()
