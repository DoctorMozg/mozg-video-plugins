"""The tier price rule of the nano-banana endpoints: tiers, input images, priced extras."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import fact_ids, tier_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_images import ImageTierRule
from falkit.models import ModelDataError

Payload = dict[str, object]
Facts = dict[str, object]


def tier_rule(facts: Facts | None = None) -> ImageTierRule:
    return ImageTierRule(
        toy_model("image", "image_tiers", tier_facts() if facts is None else facts)
    )


def tier_facts_without(*names: str) -> Facts:
    return {name: value for name, value in tier_facts().items() if name not in names}


@pytest.fixture
def tiers() -> ImageTierRule:
    return tier_rule()


class TestTierPrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.1),
            ({"resolution": None}, 0.1),
            ({"resolution": "1K"}, 0.1),
            ({"resolution": "2K"}, 0.15),
            ({"resolution": "4K"}, 0.3),
            ({"resolution": "8K"}, 0.3),
            ({"resolution": "1k"}, 0.3),
            ({"resolution": ""}, 0.3),
            ({"resolution": "0.5K"}, 0.3),
            ({"num_images": 2}, 0.2),
            ({"num_images": "3"}, 0.3),
            ({"num_images": 4, "resolution": "2K"}, 0.6),
            ({"image_urls": ["a"]}, 0.11),
            ({"image_urls": ["a", "b"]}, 0.12),
            ({"image_urls": ["x"] * 14}, 0.24),
            ({"image_urls": []}, 0.1),
            ({"image_urls": None}, 0.1),
            ({"num_images": 2, "image_urls": ["a", "b"]}, 0.24),
            ({"thinking_level": "high"}, 0.12),
            ({"thinking_level": "medium"}, 0.1),
            ({"thinking_level": "minimal"}, 0.1),
            ({"thinking_level": "HIGH"}, 0.1),
            ({"enable_web_search": True}, 0.15),
            ({"enable_web_search": False}, 0.1),
            ({"thinking_level": "high", "enable_web_search": True}, 0.17),
            (
                {
                    "num_images": 2,
                    "image_urls": ["a"],
                    "thinking_level": "high",
                    "enable_web_search": True,
                },
                0.36,
            ),
            ({"prompt": "a harbour", "aspect_ratio": "9:16", "seed": 3}, 0.1),
        ],
        ids=[
            "nothing given",
            "null resolution",
            "1K",
            "2K",
            "4K",
            "a tier the table lacks",
            "wrong case",
            "empty tier",
            "half a tier",
            "two images",
            "three images as digits",
            "four 2K images",
            "one input",
            "two inputs",
            "fourteen inputs",
            "no inputs",
            "null inputs",
            "every output counts every input",
            "high thinking",
            "medium thinking costs no more",
            "minimal thinking costs no more",
            "thinking is matched exactly",
            "web search",
            "no web search",
            "thinking and search together",
            "everything at once",
            "fields without a price",
        ],
    )
    def test_the_price_is_the_tier_plus_inputs_and_extras_for_each_output_image(
        self, tiers: ImageTierRule, payload: Payload, expected: float
    ) -> None:
        assert tiers.quote(payload).expected_usd == pytest.approx(expected)

    def test_a_missing_tier_is_counted_at_the_highest_one_wherever_it_sits_in_the_table(
        self,
    ) -> None:
        rule = tier_rule(tier_facts() | {"usd_per_image": {"4K": 0.3, "1K": 0.1, "2K": 0.15}})

        assert rule.quote({"resolution": "8K"}).expected_usd == pytest.approx(0.3)

    def test_the_payload_is_not_changed(self, tiers: ImageTierRule) -> None:
        payload: Payload = {"resolution": "2K", "image_urls": ["a"], "num_images": 2}

        tiers.quote(payload)

        assert payload == {"resolution": "2K", "image_urls": ["a"], "num_images": 2}


class TestTierWorking:
    def test_a_named_tier_shows_its_price_and_the_total(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({"resolution": "2K"}).lines == (
            "resolution 2K: $0.15 per image",
            "1 output image x $0.15 = $0.15",
        )

    def test_the_default_tier_says_that_it_was_not_given(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({}).lines == (
            "resolution 1K (not given): $0.10 per image",
            "1 output image x $0.10 = $0.10",
        )

    def test_a_missing_tier_says_which_one_it_was_counted_at(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({"resolution": "8K"}).lines == (
            "resolution '8K' is not in the price table; counted at the highest tier, 4K: "
            "$0.30 per image",
            "1 output image x $0.30 = $0.30",
        )

    def test_a_missing_tier_is_logged(
        self, tiers: ImageTierRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_images")

        tiers.quote({"resolution": "8K"})

        assert [record.getMessage() for record in caplog.records] == [
            "the image tier '8K' has no price; counted at the highest, 4K"
        ]

    def test_input_images_show_their_count_rate_and_sum(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({"resolution": "1K", "image_urls": ["a", "b"]}).lines == (
            "resolution 1K: $0.10 per image",
            "2 input images x $0.01 = $0.02 for each output image",
            "1 output image x $0.12 = $0.12",
        )

    def test_one_input_image_is_singular(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({"resolution": "1K", "image_urls": ["a"]}).lines[1] == (
            "1 input image x $0.01 = $0.01 for each output image"
        )

    def test_extras_show_what_they_add(self, tiers: ImageTierRule) -> None:
        quote = tiers.quote(
            {"resolution": "1K", "thinking_level": "high", "enable_web_search": True}
        )

        assert quote.lines == (
            "resolution 1K: $0.10 per image",
            "thinking_level high: + $0.02 for each output image",
            "web search: + $0.05 for each output image",
            "1 output image x $0.17 = $0.17",
        )

    def test_several_images_are_counted_in_the_last_line(self, tiers: ImageTierRule) -> None:
        assert tiers.quote({"resolution": "1K", "num_images": 3}).lines[-1] == (
            "3 output images x $0.10 = $0.30"
        )


class TestTierQuestions:
    @pytest.mark.parametrize(
        ("payload", "reason"),
        [
            (
                {"thinking_level": "high"},
                "thinking_level high: the vendor states no price for it on this endpoint",
            ),
            (
                {"enable_web_search": True},
                "web search: the vendor states no price for it on this endpoint",
            ),
        ],
    )
    def test_an_extra_without_a_stated_price_asks_and_costs_nothing_more(
        self, payload: Payload, reason: str
    ) -> None:
        rule = tier_rule(tier_facts_without("thinking_high_usd", "web_search_usd"))

        quote = rule.quote(payload)

        assert quote.asks == (reason,)
        assert quote.expected_usd == pytest.approx(0.1)

    def test_a_priced_extra_asks_nothing(self, tiers: ImageTierRule) -> None:
        quote = tiers.quote({"thinking_level": "high", "enable_web_search": True})

        assert quote.asks == ()

    def test_an_extra_that_is_not_requested_asks_nothing_even_without_a_price(self) -> None:
        rule = tier_rule(tier_facts_without("thinking_high_usd", "web_search_usd"))

        quote = rule.quote({"thinking_level": "medium", "enable_web_search": False})

        assert quote.asks == ()

    def test_inputs_to_a_model_with_no_input_charge_cost_nothing_and_ask_nothing(self) -> None:
        rule = tier_rule(tier_facts_without("usd_per_input_image"))

        quote = rule.quote({"image_urls": ["a", "b", "c"]})

        assert quote.expected_usd == pytest.approx(0.1)
        assert quote.asks == ()
        assert len(quote.lines) == 2


class TestTierRowsRead:
    @pytest.mark.parametrize(
        ("payload", "rows"),
        [
            ({"resolution": "2K"}, ["toy:usd_per_image"]),
            ({}, ["toy:default_resolution", "toy:usd_per_image"]),
            (
                {"resolution": "2K", "image_urls": ["a"]},
                ["toy:usd_per_image", "toy:usd_per_input_image"],
            ),
            ({"resolution": "2K", "image_urls": []}, ["toy:usd_per_image"]),
            (
                {"resolution": "2K", "thinking_level": "high"},
                ["toy:thinking_high_usd", "toy:usd_per_image"],
            ),
            (
                {"resolution": "2K", "enable_web_search": True},
                ["toy:usd_per_image", "toy:web_search_usd"],
            ),
            ({"resolution": "2K", "thinking_level": "medium"}, ["toy:usd_per_image"]),
        ],
        ids=[
            "the table",
            "the default too",
            "an input charge",
            "no input, no charge row",
            "thinking",
            "search",
            "thinking not high",
        ],
    )
    def test_only_the_rows_that_decided_the_price_are_listed(
        self, tiers: ImageTierRule, payload: Payload, rows: list[str]
    ) -> None:
        assert fact_ids(tiers.quote(payload)) == rows


class TestTierRefusals:
    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ({"resolution": 1}, r"^resolution must be a text, got 1$"),
            ({"resolution": ["1K"]}, r"^resolution must be a text, got \['1K'\]$"),
            ({"num_images": 0}, r"^num_images must be a whole number from 1 to 1000000, got 0$"),
            ({"num_images": "two"}, r"^num_images must be a whole number"),
            ({"num_images": 1.5}, r"^num_images must be a whole number"),
            ({"image_urls": "a"}, r"^image_urls must be a list, got 'a'$"),
            ({"thinking_level": 5}, r"^thinking_level must be a text, got 5$"),
            ({"enable_web_search": "yes"}, r"^enable_web_search must be true or false, got 'yes'$"),
        ],
    )
    def test_a_field_of_the_wrong_type_cannot_be_priced(
        self, tiers: ImageTierRule, payload: Payload, message: str
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=message):
            tiers.quote(payload)


class TestTierBuildingFromData:
    @pytest.mark.parametrize("name", ["usd_per_image", "default_resolution"])
    def test_a_needed_fact_must_be_there(self, name: str) -> None:
        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            tier_rule(tier_facts_without(name))

    def test_a_default_without_a_price_is_refused(self) -> None:
        with pytest.raises(
            ModelDataError, match="toy:default_resolution names '8K', which has no price"
        ):
            tier_rule(tier_facts() | {"default_resolution": "8K"})

    @pytest.mark.parametrize(
        ("name", "value", "wanted"),
        [
            ("usd_per_image", 0.1, "a table of numbers"),
            ("usd_per_image", {"1K": "cheap"}, "a table of numbers"),
            ("usd_per_image", {"1K": {"low": 0.1}}, "a table of numbers"),
            ("default_resolution", 1, "a text"),
            ("usd_per_input_image", "free", "a number"),
            ("thinking_high_usd", "free", "a number"),
            ("web_search_usd", "free", "a number"),
        ],
    )
    def test_a_fact_of_the_wrong_shape_is_refused(
        self, name: str, value: object, wanted: str
    ) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold {wanted}"):
            tier_rule(tier_facts() | {name: value})
