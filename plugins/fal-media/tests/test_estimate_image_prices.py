"""The image rules on the shipped price rows: each figure of the vendor pages, cell by cell."""

from __future__ import annotations

import pytest
from falkit.estimate_images import ImageTableRule, ImageTierRule
from falkit.models import Models

# What fal prints for gpt-image-2 on 2026-10-24, in dollars: low, medium and high.
TEXT_TO_IMAGE = {
    "1024x768": (0.005, 0.037, 0.145),
    "1024x1024": (0.006, 0.053, 0.211),
    "1024x1536": (0.005, 0.042, 0.165),
    "1920x1080": (0.005, 0.040, 0.158),
    "2560x1440": (0.007, 0.056, 0.222),
    "3840x2160": (0.012, 0.101, 0.401),
}
EDIT_WITH_ONE_INPUT = {
    "1024x768": (0.011, 0.043, 0.151),
    "1024x1024": (0.015, 0.061, 0.219),
    "1024x1536": (0.018, 0.054, 0.178),
    "1920x1080": (0.017, 0.053, 0.158),
    "2560x1440": (0.019, 0.068, 0.234),
    "3840x2160": (0.024, 0.113, 0.413),
}
QUALITIES = ("low", "medium", "high")


def cells(prices: dict[str, tuple[float, float, float]]) -> list[object]:
    return [
        pytest.param(size, quality, price, id=f"{size} {quality}")
        for size, row in prices.items()
        for quality, price in zip(QUALITIES, row, strict=True)
    ]


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


class TestShippedImagePrices:
    @pytest.mark.parametrize(("size", "quality", "price"), cells(TEXT_TO_IMAGE))
    def test_gpt_image_2_costs_what_the_page_prints_for_each_cell(
        self, shipped: Models, size: str, quality: str, price: float
    ) -> None:
        rule = ImageTableRule(shipped.models["gpt-image-2"])

        quote = rule.quote({"image_size": size, "quality": quality})

        assert quote.expected_usd == pytest.approx(price)

    @pytest.mark.parametrize(("size", "quality", "price"), cells(EDIT_WITH_ONE_INPUT))
    def test_gpt_image_2_edit_costs_what_the_page_prints_for_each_cell(
        self, shipped: Models, size: str, quality: str, price: float
    ) -> None:
        rule = ImageTableRule(shipped.models["gpt-image-2-edit"])

        quote = rule.quote({"image_size": size, "quality": quality, "image_urls": ["a"]})

        assert quote.expected_usd == pytest.approx(price)

    @pytest.mark.parametrize(
        ("preset", "size"),
        [
            ("square_hd", "1024x1024"),
            ("landscape_4_3", "1024x768"),
        ],
    )
    def test_the_presets_the_table_prices_are_found_by_name(
        self, shipped: Models, preset: str, size: str
    ) -> None:
        rule = ImageTableRule(shipped.models["gpt-image-2"])

        by_name = rule.quote({"image_size": preset, "quality": "medium"})
        by_size = rule.quote({"image_size": size, "quality": "medium"})

        assert by_name.expected_usd == pytest.approx(by_size.expected_usd)

    def test_an_unpriced_preset_is_counted_at_the_dearest_size_of_its_quality(
        self, shipped: Models
    ) -> None:
        rule = ImageTableRule(shipped.models["gpt-image-2"])

        quote = rule.quote({"image_size": "landscape_16_9", "quality": "high"})

        assert quote.expected_usd == pytest.approx(0.401)

    def test_the_defaults_of_the_two_endpoints_differ_as_the_pages_say(
        self, shipped: Models
    ) -> None:
        text_to_image = ImageTableRule(shipped.models["gpt-image-2"]).quote({})
        edit = ImageTableRule(shipped.models["gpt-image-2-edit"]).quote({"image_urls": ["a"]})

        assert text_to_image.expected_usd == pytest.approx(0.145)
        assert edit.expected_usd == pytest.approx(0.413)

    def test_an_edit_adds_the_largest_text_to_edit_gap_for_each_further_input(
        self, shipped: Models
    ) -> None:
        rule = ImageTableRule(shipped.models["gpt-image-2-edit"])

        one = rule.quote({"image_size": "1024x768", "quality": "low", "image_urls": ["a"]})
        three = rule.quote(
            {"image_size": "1024x768", "quality": "low", "image_urls": ["a", "b", "c"]}
        )

        assert three.expected_usd - one.expected_usd == pytest.approx(2 * 0.013)

    @pytest.mark.parametrize(
        ("model", "resolution", "price"),
        [
            ("nano-banana-2.1", "1K", 0.04),
            ("nano-banana-2.1", "2K", 0.059),
            ("nano-banana-2.1", "4K", 0.134),
            ("nano-banana-2", "0.5K", 0.06),
            ("nano-banana-2", "1K", 0.08),
            ("nano-banana-2", "2K", 0.12),
            ("nano-banana-2", "4K", 0.16),
            ("nano-banana-pro", "1K", 0.15),
            ("nano-banana-pro", "2K", 0.15),
            ("nano-banana-pro", "4K", 0.30),
        ],
    )
    def test_the_nano_banana_family_costs_what_the_pages_state(
        self, shipped: Models, model: str, resolution: str, price: float
    ) -> None:
        quote = ImageTierRule(shipped.models[model]).quote({"resolution": resolution})

        assert quote.expected_usd == pytest.approx(price)

    @pytest.mark.parametrize(("resolution", "price"), [("1K", 0.044), ("2K", 0.063), ("4K", 0.138)])
    def test_nano_banana_2_1_edit_with_two_input_images_costs_what_the_page_states(
        self, shipped: Models, resolution: str, price: float
    ) -> None:
        rule = ImageTierRule(shipped.models["nano-banana-2.1"])

        quote = rule.quote({"resolution": resolution, "image_urls": ["a", "b"]})

        assert quote.expected_usd == pytest.approx(price)

    def test_the_extras_of_nano_banana_2_and_pro_cost_what_the_pages_state(
        self, shipped: Models
    ) -> None:
        two = ImageTierRule(shipped.models["nano-banana-2"])
        pro = ImageTierRule(shipped.models["nano-banana-pro"])

        assert two.quote({"thinking_level": "high"}).expected_usd == pytest.approx(0.082)
        assert two.quote({"enable_web_search": True}).expected_usd == pytest.approx(0.095)
        assert pro.quote({"enable_web_search": True}).expected_usd == pytest.approx(0.165)

    def test_nano_banana_2_1_asks_about_extras_the_page_does_not_price(
        self, shipped: Models
    ) -> None:
        rule = ImageTierRule(shipped.models["nano-banana-2.1"])

        quote = rule.quote({"thinking_level": "high", "enable_web_search": True})

        assert len(quote.asks) == 2
        assert quote.expected_usd == pytest.approx(0.04)
