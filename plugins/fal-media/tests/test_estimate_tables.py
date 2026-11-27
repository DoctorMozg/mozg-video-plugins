"""The table price rule of gpt-image-2: pixel size, quality, further inputs, the dearest guess."""

from __future__ import annotations

import logging

import pytest
from fal_price_docs import fact_ids, table_facts, toy_model
from falkit.estimate_core import UnpriceableInputError
from falkit.estimate_images import Cell, ImageTableRule, dearest_cell
from falkit.models import ModelDataError

Payload = dict[str, object]
Facts = dict[str, object]


def table_rule(facts: Facts | None = None) -> ImageTableRule:
    return ImageTableRule(
        toy_model("image", "image_table", table_facts() if facts is None else facts)
    )


def table_facts_with(**changes: object) -> Facts:
    return table_facts() | changes


@pytest.fixture
def table() -> ImageTableRule:
    return table_rule()


@pytest.fixture
def editing_table() -> ImageTableRule:
    return table_rule(table_facts_with(usd_per_extra_input_image=0.05))


GRID = {
    "a": {"low": 1.0, "high": 4.0},
    "b": {"low": 2.0, "high": 3.0},
    "c": {"low": 3.0, "high": 2.0},
}


class TestDearestCell:
    @pytest.mark.parametrize(
        ("size", "quality", "wanted"),
        [
            ("a", "low", Cell("a", "low", 1.0)),
            ("c", "high", Cell("c", "high", 2.0)),
            ("zz", "low", Cell("c", "low", 3.0)),
            ("zz", "high", Cell("a", "high", 4.0)),
            ("a", "auto", Cell("a", "high", 4.0)),
            ("c", "auto", Cell("c", "low", 3.0)),
            ("zz", "auto", Cell("a", "high", 4.0)),
        ],
        ids=[
            "exact low",
            "exact high",
            "unknown size at low",
            "unknown size at high",
            "unknown quality in a row",
            "unknown quality in another row",
            "nothing known",
        ],
    )
    def test_the_cell_asked_for_or_the_dearest_of_what_is_left(
        self, size: str, quality: str, wanted: Cell
    ) -> None:
        assert dearest_cell(GRID, size, quality) == wanted

    def test_a_tie_goes_to_the_first_cell_in_table_order(self) -> None:
        table = {"a": {"low": 1.0, "high": 2.0}, "b": {"low": 2.0, "high": 2.0}}

        assert dearest_cell(table, "zz", "zz") == Cell("a", "high", 2.0)

    def test_a_table_of_one_cell_answers_everything(self) -> None:
        assert dearest_cell({"a": {"low": 1.0}}, "x", "y") == Cell("a", "low", 1.0)


class TestTablePrice:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({}, 0.4),
            ({"quality": "low"}, 0.1),
            ({"quality": "medium"}, 0.2),
            ({"image_size": "big"}, 0.8),
            ({"image_size": "big", "quality": "low"}, 0.2),
            ({"image_size": "odd"}, 0.8),
            ({"image_size": "odd", "quality": "low"}, 0.2),
            ({"image_size": "auto"}, 0.8),
            ({"image_size": "auto", "quality": "low"}, 0.2),
            ({"quality": "auto"}, 0.4),
            ({"image_size": "big", "quality": "auto"}, 0.8),
            ({"image_size": "odd", "quality": "auto"}, 0.8),
            ({"image_size": "100x100"}, 0.4),
            ({"image_size": {"width": 100, "height": 100}}, 0.4),
            ({"image_size": {"width": 200, "height": 200}, "quality": "low"}, 0.2),
            ({"image_size": {"width": 150, "height": 150}}, 0.8),
            ({"image_size": {"width": 100, "height": 200}}, 0.8),
            ({"num_images": 3}, 1.2),
            ({"num_images": 2, "image_size": "big", "quality": "low"}, 0.4),
            ({"image_urls": ["a", "b", "c"]}, 0.4),
            ({"image_size": None, "quality": None}, 0.4),
        ],
        ids=[
            "the defaults",
            "low",
            "medium",
            "a bigger preset",
            "a bigger preset at low",
            "a preset with no price row",
            "a preset with no price row at low",
            "auto size",
            "auto size at low",
            "auto quality",
            "auto quality at a bigger size",
            "no row and auto quality",
            "pixel text as it is",
            "an exact object",
            "an exact object at low",
            "an object with no row",
            "an object with a mixed shape",
            "three images",
            "two bigger low images",
            "inputs of a text-to-image model",
            "nulls",
        ],
    )
    def test_the_price_is_the_cell_or_the_dearest_match_times_the_images(
        self, table: ImageTableRule, payload: Payload, expected: float
    ) -> None:
        assert table.quote(payload).expected_usd == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"image_urls": ["a"]}, 0.4),
            ({"image_urls": ["a", "b", "c"]}, 0.5),
            ({"image_urls": []}, 0.4),
            ({"num_images": 2, "image_urls": ["a", "b", "c"]}, 1.0),
        ],
        ids=["one input is in the table price", "three inputs", "no inputs", "every output again"],
    )
    def test_an_edit_pays_for_each_input_beyond_the_first(
        self, editing_table: ImageTableRule, payload: Payload, expected: float
    ) -> None:
        assert editing_table.quote(payload).expected_usd == pytest.approx(expected)

    def test_width_comes_before_height_in_the_size_of_an_object(self) -> None:
        wide = {"low": 0.1, "medium": 0.2, "high": 0.6}
        tall = {"low": 0.1, "medium": 0.2, "high": 0.7}
        prices = table_facts()["usd_per_image"]
        assert isinstance(prices, dict)
        rule = table_rule(
            table_facts_with(usd_per_image=prices | {"100x200": wide, "200x100": tall})
        )

        assert rule.quote({"image_size": {"width": 100, "height": 200}}).expected_usd == (
            pytest.approx(0.6)
        )
        assert rule.quote({"image_size": {"width": 200, "height": 100}}).expected_usd == (
            pytest.approx(0.7)
        )

    def test_the_payload_is_not_changed(self, table: ImageTableRule) -> None:
        payload: Payload = {"image_size": {"width": 100, "height": 100}, "quality": "low"}

        table.quote(payload)

        assert payload == {"image_size": {"width": 100, "height": 100}, "quality": "low"}


class TestTableWorking:
    def test_an_exact_cell_shows_its_price(self, table: ImageTableRule) -> None:
        assert table.quote({"image_size": "big", "quality": "low"}).lines == (
            "200x200 at low: $0.20 per image",
            "1 output image x $0.20 = $0.20",
        )

    def test_a_missing_cell_says_which_one_it_was_counted_at(self, table: ImageTableRule) -> None:
        assert table.quote({"image_size": "odd"}).lines == (
            "300x300 at high is not in the price table; counted at the dearest match, "
            "200x200 at high: $0.80 per image",
            "1 output image x $0.80 = $0.80",
        )

    def test_auto_is_a_size_the_table_lacks(self, table: ImageTableRule) -> None:
        assert table.quote({"image_size": "auto", "quality": "low"}).lines[0] == (
            "auto at low is not in the price table; counted at the dearest match, "
            "200x200 at low: $0.20 per image"
        )

    def test_a_quality_the_table_lacks_is_a_guess_even_when_the_size_is_known(
        self, table: ImageTableRule
    ) -> None:
        assert table.quote({"quality": "auto"}).lines[0] == (
            "100x100 at auto is not in the price table; counted at the dearest match, "
            "100x100 at high: $0.40 per image"
        )

    def test_a_missing_cell_is_logged(
        self, table: ImageTableRule, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_images")

        table.quote({"image_size": "odd"})

        assert [record.getMessage() for record in caplog.records] == [
            "no price for 300x300 at high; counted at 200x200 at high"
        ]

    def test_further_inputs_show_their_count_rate_and_sum(
        self, editing_table: ImageTableRule
    ) -> None:
        assert editing_table.quote({"image_urls": ["a", "b", "c"]}).lines == (
            "100x100 at high: $0.40 per image",
            "2 input images beyond the first x $0.05 = $0.10 for each output image",
            "1 output image x $0.50 = $0.50",
        )

    def test_one_further_input_is_singular(self, editing_table: ImageTableRule) -> None:
        assert editing_table.quote({"image_urls": ["a", "b"]}).lines[1] == (
            "1 input image beyond the first x $0.05 = $0.05 for each output image"
        )

    def test_several_images_are_counted_in_the_last_line(self, table: ImageTableRule) -> None:
        assert table.quote({"num_images": 4}).lines[-1] == "4 output images x $0.40 = $1.60"


class TestTableRowsRead:
    @pytest.mark.parametrize(
        ("payload", "rows"),
        [
            (
                {},
                [
                    "toy:default_image_size",
                    "toy:default_quality",
                    "toy:image_size_presets",
                    "toy:usd_per_image",
                ],
            ),
            (
                {"image_size": "big", "quality": "low"},
                ["toy:image_size_presets", "toy:usd_per_image"],
            ),
            ({"image_size": "400x400", "quality": "low"}, ["toy:usd_per_image"]),
            ({"image_size": {"width": 1, "height": 1}, "quality": "low"}, ["toy:usd_per_image"]),
            (
                {"image_size": "big"},
                ["toy:default_quality", "toy:image_size_presets", "toy:usd_per_image"],
            ),
        ],
        ids=[
            "every default",
            "a preset and a quality",
            "a size that is no preset",
            "a size as an object",
            "only the quality is defaulted",
        ],
    )
    def test_only_the_rows_that_decided_the_price_are_listed(
        self, table: ImageTableRule, payload: Payload, rows: list[str]
    ) -> None:
        assert fact_ids(table.quote(payload)) == rows

    def test_the_extra_input_row_is_listed_only_when_it_was_used(
        self, editing_table: ImageTableRule
    ) -> None:
        one = editing_table.quote({"image_size": "big", "quality": "low", "image_urls": ["a"]})
        two = editing_table.quote({"image_size": "big", "quality": "low", "image_urls": ["a", "b"]})

        assert "toy:usd_per_extra_input_image" not in fact_ids(one)
        assert "toy:usd_per_extra_input_image" in fact_ids(two)


class TestTableRefusals:
    @pytest.mark.parametrize(
        "size",
        [
            5,
            True,
            ["small"],
            {},
            {"width": 100},
            {"height": 100},
            {"width": 0, "height": 100},
            {"width": 100, "height": -1},
            {"width": "100", "height": "100"},
            {"width": 100.0, "height": 100.0},
            {"width": True, "height": True},
        ],
    )
    def test_a_size_that_is_neither_a_name_nor_a_width_and_height_cannot_be_priced(
        self, table: ImageTableRule, size: object
    ) -> None:
        with pytest.raises(
            UnpriceableInputError,
            match=r"^image_size must be a preset name or an object with a width and a height, got ",
        ):
            table.quote({"image_size": size})

    @pytest.mark.parametrize(
        ("payload", "message"),
        [
            ({"quality": 3}, r"^quality must be a text, got 3$"),
            ({"num_images": 0}, r"^num_images must be a whole number"),
            ({"image_urls": "a"}, r"^image_urls must be a list"),
        ],
    )
    def test_a_field_of_the_wrong_type_cannot_be_priced(
        self, editing_table: ImageTableRule, payload: Payload, message: str
    ) -> None:
        with pytest.raises(UnpriceableInputError, match=message):
            editing_table.quote(payload)


class TestTableBuildingFromData:
    @pytest.mark.parametrize(
        "name", ["usd_per_image", "image_size_presets", "default_image_size", "default_quality"]
    )
    def test_a_needed_fact_must_be_there(self, name: str) -> None:
        facts = {key: value for key, value in table_facts().items() if key != name}

        with pytest.raises(ModelDataError, match=f"the model toy has no fact '{name}'"):
            table_rule(facts)

    @pytest.mark.parametrize(
        ("name", "value", "wanted"),
        [
            ("usd_per_image", {"a": 1.0}, "a table of numbers"),
            ("usd_per_image", 1.0, "a table of tables of numbers"),
            ("image_size_presets", {"a": 1}, "a table of texts"),
            ("image_size_presets", "plain", "a table of texts"),
            ("default_image_size", 5, "a text"),
            ("default_quality", 5, "a text"),
            ("usd_per_extra_input_image", "free", "a number"),
        ],
    )
    def test_a_fact_of_the_wrong_shape_is_refused(
        self, name: str, value: object, wanted: str
    ) -> None:
        with pytest.raises(ModelDataError, match=f"toy:{name} must hold {wanted}"):
            table_rule(table_facts_with(**{name: value}))
