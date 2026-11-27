"""The area price rule of Seedream on the shipped price rows: bands, further inputs, the cap."""

from __future__ import annotations

import pytest
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_images import ImageAreaRule
from falkit.models import Models

SHIPPED = Models.load().models


@pytest.fixture(scope="module")
def text_to_image() -> ImageAreaRule:
    return ImageAreaRule(SHIPPED["seedream-v5-pro"])


@pytest.fixture(scope="module")
def edit() -> ImageAreaRule:
    return ImageAreaRule(SHIPPED["seedream-v5-pro-edit"])


def square(side: int) -> dict[str, int]:
    return {"width": side, "height": side}


class TestBands:
    @pytest.mark.parametrize(
        ("size", "expected"),
        [
            (square(1024), 0.0675),
            (square(1536), 0.0675),
            ({"width": 1920, "height": 1080}, 0.0675),
            ({"width": 1537, "height": 1536}, 0.135),
            (square(2048), 0.135),
        ],
    )
    def test_an_output_size_costs_the_price_of_its_area_band(
        self, text_to_image: ImageAreaRule, size: dict[str, int], expected: float
    ) -> None:
        quote = text_to_image.quote({"image_size": size})

        assert quote.expected_usd == pytest.approx(expected)
        assert quote.asks == ()

    @pytest.mark.parametrize("size", [None, "auto_2K", "auto_1K", "square_hd", "landscape_4_3"])
    def test_a_size_with_no_stated_area_is_counted_in_the_highest_band(
        self, text_to_image: ImageAreaRule, size: str | None
    ) -> None:
        quote = text_to_image.quote({"image_size": size})

        assert quote.expected_usd == pytest.approx(0.135)
        assert "no stated area" in quote.lines[0]
        assert quote.asks == ()

    def test_an_area_above_the_last_band_asks_and_is_counted_at_the_highest_price(
        self, text_to_image: ImageAreaRule
    ) -> None:
        quote = text_to_image.quote({"image_size": {"width": 2400, "height": 1900}})

        assert quote.expected_usd == pytest.approx(0.135)
        assert len(quote.asks) == 1
        assert "2400x1900" in quote.asks[0]

    @pytest.mark.parametrize("size", [{"width": 0, "height": 5}, {"width": 5}, {}, 7, ["a"]])
    def test_a_size_that_is_no_size_cannot_be_priced(
        self, text_to_image: ImageAreaRule, size: object
    ) -> None:
        with pytest.raises(UnpriceableInputError, match="image_size must be"):
            text_to_image.quote({"image_size": size})

    @pytest.mark.parametrize(("count", "expected"), [(1, 0.0675), (2, 0.135), (6, 0.405)])
    def test_every_output_image_is_paid(
        self, text_to_image: ImageAreaRule, count: int, expected: float
    ) -> None:
        quote = text_to_image.quote({"image_size": square(1536), "num_images": count})

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_example_of_the_page_is_two_images_at_1536_for_0_135(
        self, text_to_image: ImageAreaRule
    ) -> None:
        assert text_to_image.quote(
            {"image_size": square(1536), "num_images": 2}
        ).expected_usd == pytest.approx(0.135)


class TestFurtherInputs:
    @pytest.mark.parametrize(
        ("images", "expected"),
        [(0, 0.0675), (1, 0.0675), (2, 0.072), (3, 0.0765), (10, 0.108)],
    )
    def test_the_first_input_is_free_and_each_further_one_adds_to_every_output(
        self, edit: ImageAreaRule, images: int, expected: float
    ) -> None:
        quote = edit.quote({"image_size": square(1536), "image_urls": ["x"] * images})

        assert quote.expected_usd == pytest.approx(expected)

    def test_the_extra_is_paid_for_each_output_image(self, edit: ImageAreaRule) -> None:
        quote = edit.quote(
            {"image_size": square(2048), "image_urls": ["a", "b", "c"], "num_images": 2}
        )

        assert quote.expected_usd == pytest.approx(2 * (0.135 + 2 * 0.0045))

    def test_the_default_edit_counts_the_highest_band(self, edit: ImageAreaRule) -> None:
        assert edit.quote({"image_urls": ["a"]}).expected_usd == pytest.approx(0.135)

    def test_text_to_image_has_no_input_charge(self, text_to_image: ImageAreaRule) -> None:
        quote = text_to_image.quote({"image_size": square(1536), "image_urls": ["a", "b", "c"]})

        assert quote.expected_usd == pytest.approx(0.0675)
