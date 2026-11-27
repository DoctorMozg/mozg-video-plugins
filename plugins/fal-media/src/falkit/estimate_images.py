"""The image price rules: tables by resolution tier, by pixel size and quality, and by area."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from falkit.estimate_core import Fields, Quote, QuoteBuilder, UnpriceableInputError, usd
from falkit.models import Fact, Model, ModelDataError
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)


def _images(count: int) -> str:
    return "image" if count == 1 else "images"


def _total_line(count: int, per_image: float, expected: float) -> str:
    return f"{count} output {_images(count)} x {usd(per_image)} = {usd(expected)}"


class ImageTierRule:
    """Prices a nano-banana endpoint: a price by resolution tier plus the extras the page names."""

    def __init__(self, model: Model) -> None:
        self._table_fact = model.fact("usd_per_image")
        self._table = self._table_fact.numbers()
        self._default = model.fact("default_resolution")
        if self._default.text() not in self._table:
            raise ModelDataError(
                f"the fact {self._default.id} names {self._default.text()!r}, which has no price"
            )
        self._input_fact = model.optional_fact("usd_per_input_image")
        self._thinking_fact = model.optional_fact("thinking_high_usd")
        self._search_fact = model.optional_fact("web_search_usd")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        for fact in (self._input_fact, self._thinking_fact, self._search_fact):
            if fact is not None:
                fact.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._table_fact)
        per_image = self._tier_price(fields, notes)
        per_image += self._input_images(fields, notes)
        high_thinking = fields.text("thinking_level") == "high"
        per_image += self._extra(high_thinking, self._thinking_fact, "thinking_level high", notes)
        per_image += self._extra(
            fields.flag("enable_web_search"), self._search_fact, "web search", notes
        )
        count = fields.count("num_images") or 1
        expected = count * per_image
        notes.line(_total_line(count, per_image, expected))
        return notes.build(expected)

    def _tier_price(self, fields: Fields, notes: QuoteBuilder) -> float:
        asked = fields.text("resolution")
        tier = self._default.text() if asked is None else asked
        if asked is None:
            notes.use(self._default)
        if tier in self._table:
            note = " (not given)" if asked is None else ""
            notes.line(f"resolution {tier}{note}: {usd(self._table[tier])} per image")
            return self._table[tier]
        top = max(self._table, key=lambda name: self._table[name])
        LOG.info("the image tier %s has no price; counted at the highest, %s", quoted(tier), top)
        notes.line(
            f"resolution {quoted(tier)} is not in the price table; counted at the highest tier, "
            f"{top}: {usd(self._table[top])} per image"
        )
        return self._table[top]

    def _input_images(self, fields: Fields, notes: QuoteBuilder) -> float:
        inputs = len(fields.items("image_urls"))
        if not inputs or self._input_fact is None:
            return 0.0
        notes.use(self._input_fact)
        rate = self._input_fact.number()
        notes.line(
            f"{inputs} input {_images(inputs)} x {usd(rate)} = {usd(inputs * rate)} "
            "for each output image"
        )
        return inputs * rate

    @staticmethod
    def _extra(requested: bool, fact: Fact | None, what: str, notes: QuoteBuilder) -> float:
        if not requested:
            return 0.0
        if fact is None:
            notes.ask(f"{what}: the vendor states no price for it on this endpoint")
            return 0.0
        notes.use(fact)
        notes.line(f"{what}: + {usd(fact.number())} for each output image")
        return fact.number()


@dataclass(frozen=True)
class Cell:
    size: str
    quality: str
    price: float


def dearest_cell(table: Mapping[str, Mapping[str, float]], size: str, quality: str) -> Cell:
    """The cell asked for; if its size or quality is missing, the dearest of the cells left."""
    rows = {size: table[size]} if size in table else table
    cells = [
        Cell(row_size, name, price) for row_size, row in rows.items() for name, price in row.items()
    ]
    matching = [cell for cell in cells if cell.quality == quality]
    return max(matching or cells, key=lambda cell: cell.price)


class ImageTableRule:
    """Prices gpt-image-2: a price by pixel size and quality; an edit adds its further inputs."""

    def __init__(self, model: Model) -> None:
        self._table_fact = model.fact("usd_per_image")
        self._table = self._table_fact.number_tables()
        self._presets_fact = model.fact("image_size_presets")
        self._presets = self._presets_fact.texts()
        self._default_size = model.fact("default_image_size")
        self._default_quality = model.fact("default_quality")
        self._extra_input = model.optional_fact("usd_per_extra_input_image")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        self._default_size.text()
        self._default_quality.text()
        if self._extra_input is not None:
            self._extra_input.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._table_fact)
        size = self._size(fields, notes)
        quality = self._quality(fields, notes)
        cell = dearest_cell(self._table, size, quality)
        if (cell.size, cell.quality) == (size, quality):
            notes.line(f"{size} at {quality}: {usd(cell.price)} per image")
        else:
            LOG.info(
                "no price for %s at %s; counted at %s at %s", size, quality, cell.size, cell.quality
            )
            notes.line(
                f"{size} at {quality} is not in the price table; counted at the dearest match, "
                f"{cell.size} at {cell.quality}: {usd(cell.price)} per image"
            )
        per_image = cell.price + self._further_inputs(fields, notes)
        count = fields.count("num_images") or 1
        expected = count * per_image
        notes.line(_total_line(count, per_image, expected))
        return notes.build(expected)

    def _size(self, fields: Fields, notes: QuoteBuilder) -> str:
        asked = fields.value("image_size")
        if asked is None:
            notes.use(self._default_size)
            asked = self._default_size.text()
        if isinstance(asked, str):
            if asked in self._presets:
                notes.use(self._presets_fact)
            return self._presets.get(asked, asked)
        if isinstance(asked, Mapping):
            width, height = asked.get("width"), asked.get("height")
            if is_whole(width) and is_whole(height) and width > 0 and height > 0:
                return f"{width}x{height}"
        raise UnpriceableInputError(
            "image_size must be a preset name or an object with a width and a height, "
            f"got {quoted(asked)}"
        )

    def _quality(self, fields: Fields, notes: QuoteBuilder) -> str:
        asked = fields.text("quality")
        if asked is not None:
            return asked
        notes.use(self._default_quality)
        return self._default_quality.text()

    def _further_inputs(self, fields: Fields, notes: QuoteBuilder) -> float:
        if self._extra_input is None:
            return 0.0
        further = max(0, len(fields.items("image_urls")) - 1)
        if not further:
            return 0.0
        notes.use(self._extra_input)
        rate = self._extra_input.number()
        notes.line(
            f"{further} input {_images(further)} beyond the first x {usd(rate)} = "
            f"{usd(further * rate)} for each output image"
        )
        return further * rate


class ImageAreaRule:
    """Prices a Seedream endpoint: a price by the area of each output image, plus further inputs."""

    def __init__(self, model: Model) -> None:
        self._table_fact = model.fact("usd_per_image")
        self._bands = sorted(
            (self._area_of(name), name, price) for name, price in self._table_fact.numbers().items()
        )
        self._extra_input = model.optional_fact("usd_per_additional_input_image")
        # Read once now, so a wrong value fails when the rules are built and not at the first quote.
        if self._extra_input is not None:
            self._extra_input.number()

    def quote(self, payload: Mapping[str, object]) -> Quote:
        fields = Fields(payload)
        notes = QuoteBuilder()
        notes.use(self._table_fact)
        per_image = self._band_price(fields.value("image_size"), notes)
        per_image += self._further_inputs(fields, notes)
        count = fields.count("num_images") or 1
        expected = count * per_image
        notes.line(_total_line(count, per_image, expected))
        return notes.build(expected)

    def _band_price(self, size: object, notes: QuoteBuilder) -> float:
        _, top_name, top_price = self._bands[-1]
        if size is None or isinstance(size, str):
            # The page gives no area for a default or a named size, so it can only be bounded.
            shown = "the default size" if size is None else f"size {quoted(size)}"
            notes.line(
                f"{shown} has no stated area; counted in the highest band, up to {top_name}: "
                f"{usd(top_price)} per image"
            )
            return top_price
        label, area = self._area_asked(size)
        for band_area, name, price in self._bands:
            if area <= band_area:
                notes.line(f"{label} is within {name}: {usd(price)} per image")
                return price
        LOG.info("the area of %s is above the largest priced band, %s", label, top_name)
        notes.ask(
            f"image_size {label}: the vendor states no price above {top_name}; "
            f"counted at {usd(top_price)}"
        )
        return top_price

    @staticmethod
    def _area_of(band: str) -> int:
        width, separator, height = band.partition("x")
        if not (separator and width.isdecimal() and height.isdecimal()):
            raise ModelDataError(f"the price band {band!r} must be a size like 1536x1536")
        return int(width) * int(height)

    @staticmethod
    def _area_asked(size: object) -> tuple[str, int]:
        if isinstance(size, Mapping):
            width, height = size.get("width"), size.get("height")
            if is_whole(width) and is_whole(height) and width > 0 and height > 0:
                return f"{width}x{height}", width * height
        raise UnpriceableInputError(
            "image_size must be a size name or an object with a width and a height, "
            f"got {quoted(size)}"
        )

    def _further_inputs(self, fields: Fields, notes: QuoteBuilder) -> float:
        if self._extra_input is None:
            return 0.0
        further = max(0, len(fields.items("image_urls")) - 1)
        if not further:
            return 0.0
        notes.use(self._extra_input)
        rate = self._extra_input.number()
        notes.line(
            f"{further} input {_images(further)} beyond the first x {usd(rate)} = "
            f"{usd(further * rate)} for each output image"
        )
        return further * rate
