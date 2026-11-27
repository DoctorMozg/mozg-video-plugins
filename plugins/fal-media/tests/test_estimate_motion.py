"""The motion control price rule: the seconds of the reference video at the rate of its tier."""

from __future__ import annotations

import pytest
from fal_price_docs import ENDPOINT, Measured, toy_model, toy_models
from falkit.estimate import Estimator
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_motion import MotionControlRule
from falkit.models import ModelDataError

REFERENCE = "https://v3.fal.media/files/zebra/dance.mp4"
STILL = "https://v3.fal.media/files/lion/still.png"


def facts(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "usd_per_second": 0.2,
        "output_seconds_per_reference_second": 1,
        "reference_max_seconds.video": 30,
        "reference_max_seconds.image": 10,
    }
    return base | changes


def rule(known: dict[str, object] | None = None, **changes: object) -> MotionControlRule:
    model = toy_model("video", "motion_control", facts(**changes))
    return MotionControlRule(model, None if known is None else Measured(known))


def request(orientation: str | None = "video", **fields: object) -> dict[str, object]:
    return {
        "image_url": STILL,
        "video_url": REFERENCE,
        "character_orientation": orientation,
        **fields,
    }


class TestPrice:
    @pytest.mark.parametrize(
        ("seconds", "expected"), [(1, 0.2), (7.5, 1.5), (10, 2.0), (29.99, 5.998), (30, 6.0)]
    )
    def test_the_seconds_of_the_reference_are_priced_at_the_rate(
        self, seconds: float, expected: float
    ) -> None:
        quote = rule({REFERENCE: seconds}).quote(request())

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_rate_and_the_factor_come_from_the_data(self) -> None:
        both = rule({REFERENCE: 10}, usd_per_second=0.07, output_seconds_per_reference_second=2)

        assert both.quote(request()).expected_usd == pytest.approx(1.4)

    def test_the_still_and_the_other_fields_do_not_change_the_price(self) -> None:
        plain = rule({REFERENCE: 10, STILL: 25}).quote(request()).expected_usd

        busy = rule({REFERENCE: 10, STILL: 25}).quote(
            request(prompt="a dancer", keep_original_sound=False, elements=[{"x": 1}])
        )

        assert busy.expected_usd == pytest.approx(plain)

    def test_a_reference_of_unknown_length_counts_at_the_limit_of_its_orientation(self) -> None:
        unknown = rule()

        assert unknown.quote(request("video")).expected_usd == pytest.approx(6.0)
        assert unknown.quote(request("image")).expected_usd == pytest.approx(2.0)

    @pytest.mark.parametrize("junk", [None, 0, -3, "ten", float("nan")])
    def test_a_length_that_is_no_positive_number_counts_at_the_limit(self, junk: object) -> None:
        assert rule({REFERENCE: junk}).quote(request("image")).expected_usd == pytest.approx(2.0)

    def test_a_request_with_no_reference_counts_at_the_limit(self) -> None:
        quote = rule({}).quote({"image_url": STILL, "character_orientation": "video"})

        assert quote.expected_usd == pytest.approx(6.0)
        assert "not known beforehand" in quote.lines[0]

    def test_the_quote_names_the_rows_it_read_including_the_limit_of_the_orientation(self) -> None:
        quote = rule({REFERENCE: 5}).quote(request("image"))

        assert sorted(fact.id for fact in quote.facts) == [
            "toy:output_seconds_per_reference_second",
            "toy:reference_max_seconds.image",
            "toy:usd_per_second",
        ]


class TestOrientation:
    def test_a_request_without_one_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"character_orientation is missing"):
            rule({REFERENCE: 5}).quote(request(None))

    def test_a_value_with_no_limit_cannot_be_priced(self) -> None:
        with pytest.raises(UnpriceableInputError, match=r"'both' has no price.*video, image"):
            rule({REFERENCE: 5}).quote(request("both"))

    @pytest.mark.parametrize(("orientation", "limit"), [("video", 30), ("image", 10)])
    def test_a_reference_over_the_limit_of_its_orientation_is_refused(
        self, orientation: str, limit: int
    ) -> None:
        over = rule({REFERENCE: limit + 0.01})

        with pytest.raises(UnpriceableInputError, match=rf"takes at most {limit} s"):
            over.quote(request(orientation))

    def test_a_reference_at_the_limit_is_priced(self) -> None:
        assert rule({REFERENCE: 10}).quote(request("image")).expected_usd == pytest.approx(2.0)

    def test_a_reference_that_suits_one_orientation_is_refused_by_the_other(self) -> None:
        eleven = rule({REFERENCE: 11})

        assert eleven.quote(request("video")).expected_usd == pytest.approx(2.2)
        with pytest.raises(UnpriceableInputError):
            eleven.quote(request("image"))


class TestData:
    def test_a_factor_of_zero_is_refused_when_the_rule_is_built(self) -> None:
        with pytest.raises(ModelDataError, match=r"must be above 0"):
            rule(output_seconds_per_reference_second=0)

    def test_a_model_without_limits_is_refused_when_the_rule_is_built(self) -> None:
        model = toy_model(
            "video",
            "motion_control",
            {"usd_per_second": 0.2, "output_seconds_per_reference_second": 1},
        )

        with pytest.raises(ModelDataError, match=r"no reference_max_seconds"):
            MotionControlRule(model)

    def test_the_estimator_adds_the_margin_to_the_worst_case(self) -> None:
        models = toy_models("video", "motion_control", facts())
        estimator = Estimator(models, lengths=Measured({REFERENCE: 10}))

        found = estimator.estimate(ENDPOINT, request())

        assert (found.expected_usd, found.worst_case_usd) == (2.0, 2.1)
