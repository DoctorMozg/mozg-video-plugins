"""A sheet cut into panels: the grid as typed, and the box of each panel with its inset."""

from __future__ import annotations

import pytest
from dramakit.panel_grid import MAX_SIDE, MIN_CELL, Box, Grid, PixelSize, panel_boxes, parse_grid


class TestParsingTheGrid:
    @pytest.mark.parametrize(
        ("text", "rows", "cols"),
        [("2x4", 2, 4), ("1x1", 1, 1), ("3X3", 3, 3), (" 2x4 ", 2, 4), ("10x1", 10, 1)],
    )
    def test_rows_by_columns_in_either_case_of_the_x(self, text: str, rows: int, cols: int) -> None:
        assert parse_grid(text) == Grid(rows, cols)

    @pytest.mark.parametrize(
        "text", ["", " ", "4", "2x", "x4", "2 x 4", "2*4", "-1x4", "2x4x1", "2.5x4", "axb"]
    )
    def test_anything_but_rows_x_columns_is_refused_with_an_example(self, text: str) -> None:
        with pytest.raises(ValueError, match=r"ROWSxCOLS|non-empty"):
            parse_grid(text)

    @pytest.mark.parametrize("text", ["0x4", "2x0", f"{MAX_SIDE + 1}x2", f"2x{MAX_SIDE + 1}"])
    def test_a_side_of_no_panels_or_of_too_many_is_refused(self, text: str) -> None:
        with pytest.raises(ValueError, match=rf"1 to {MAX_SIDE} panels"):
            parse_grid(text)

    def test_a_grid_counts_its_panels(self) -> None:
        assert Grid(2, 4).count == 8


class TestTheBoxOfEachPanel:
    def test_panels_come_in_reading_order_row_by_row(self) -> None:
        boxes = panel_boxes(PixelSize(800, 400), Grid(2, 4))

        assert [(box.x, box.y) for box in boxes] == [
            (2, 2), (202, 2), (402, 2), (602, 2),
            (2, 202), (202, 202), (402, 202), (602, 202),
        ]  # fmt: skip

    def test_one_percent_of_a_panel_is_dropped_on_every_side(self) -> None:
        [first, *_] = panel_boxes(PixelSize(800, 400), Grid(2, 4))

        assert (first.width, first.height) == (196, 196)

    def test_a_grid_of_one_panel_is_the_picture_less_its_edge(self) -> None:
        [only] = panel_boxes(PixelSize(1000, 500), Grid(1, 1))

        assert only == Box(10, 5, 980, 490)

    def test_panels_of_a_size_that_does_not_divide_still_tile_without_overlap(self) -> None:
        boxes = panel_boxes(PixelSize(1001, 503), Grid(3, 3))

        rights = [box.x + box.width for box in boxes[:3]]
        lefts = [box.x for box in boxes[1:3]]
        assert all(right < left for right, left in zip(rights, lefts, strict=False))
        assert all(box.x + box.width <= 1001 and box.y + box.height <= 503 for box in boxes)

    def test_a_small_panel_loses_no_pixel_when_a_percent_is_less_than_one_pixel(self) -> None:
        [first, *_] = panel_boxes(PixelSize(80, 40), Grid(2, 4))

        assert first == Box(0, 0, 20, 20)

    @pytest.mark.parametrize(
        "size", [PixelSize(3, 100), PixelSize(63, 400), PixelSize(800, 31)], ids=str
    )
    def test_a_picture_too_small_to_hold_a_face_in_each_panel_is_refused(
        self, size: PixelSize
    ) -> None:
        with pytest.raises(ValueError, match=rf"too small for a 2x4 grid.*under {MIN_CELL}"):
            panel_boxes(size, Grid(2, 4))

    def test_a_panel_of_exactly_the_least_size_is_cut(self) -> None:
        boxes = panel_boxes(PixelSize(4 * MIN_CELL, 2 * MIN_CELL), Grid(2, 4))

        assert len(boxes) == 8


class TestSizes:
    @pytest.mark.parametrize(("width", "height"), [(0, 5), (5, 0), (-1, 5)])
    def test_a_picture_has_pixels(self, width: int, height: int) -> None:
        with pytest.raises(ValueError, match="whole number"):
            PixelSize(width, height)

    def test_it_reads_as_width_by_height(self) -> None:
        assert str(PixelSize(1376, 768)) == "1376x768"
