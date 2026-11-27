"""A contact sheet cut into panels: the grid the user names and the box of each panel."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from dramakit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

# The share of a panel dropped on each side, to lose the gutter lines a generator draws between.
INSET = 0.01
# Panels along one side; a bigger grid is a typo, since no face sheet is cut so fine.
MAX_SIDE = 10
# A cell with fewer pixels than this on a side holds no face, so the grid must be a typo.
MIN_CELL = 16

_GRID = re.compile(r"(\d+)[xX](\d+)")


@dataclass(frozen=True)
class PixelSize:
    width: int
    height: int

    def __post_init__(self) -> None:
        require_whole(self.width, "the width of a picture", 1)
        require_whole(self.height, "the height of a picture", 1)

    def __str__(self) -> str:
        return f"{self.width}x{self.height}"


@dataclass(frozen=True)
class Box:
    """A rectangle of a picture in pixels: its top left corner and its size."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Grid:
    rows: int
    cols: int

    def __post_init__(self) -> None:
        require_whole(self.rows, "the rows of a grid", 1)
        require_whole(self.cols, "the columns of a grid", 1)

    @property
    def count(self) -> int:
        return self.rows * self.cols


def parse_grid(text: str) -> Grid:
    """The grid of `ROWSxCOLS`, such as `2x4`: two rows of four panels."""
    require_text(text, "the grid")
    found = _GRID.fullmatch(text.strip())
    if found is None:
        raise ValueError(f"the grid must be ROWSxCOLS, such as 2x4, got {text!r}")
    rows, cols = int(found.group(1)), int(found.group(2))
    if not (1 <= rows <= MAX_SIDE and 1 <= cols <= MAX_SIDE):
        raise ValueError(f"a grid has 1 to {MAX_SIDE} panels along a side, got {text!r}")
    return Grid(rows, cols)


def panel_boxes(size: PixelSize, grid: Grid) -> tuple[Box, ...]:
    """The box of every panel in reading order (row by row, left to right), each cut in by
    `INSET` on all sides. A picture too small for the grid is refused.
    """
    boxes = []
    for row in range(grid.rows):
        for col in range(grid.cols):
            boxes.append(_panel(size, grid, row, col))
    LOG.debug("a %s picture in a %dx%d grid: %s", size, grid.rows, grid.cols, boxes[0])
    return tuple(boxes)


def _panel(size: PixelSize, grid: Grid, row: int, col: int) -> Box:
    left, right = col * size.width // grid.cols, (col + 1) * size.width // grid.cols
    top, bottom = row * size.height // grid.rows, (row + 1) * size.height // grid.rows
    if right - left < MIN_CELL or bottom - top < MIN_CELL:
        raise ValueError(
            f"a {size} picture is too small for a {grid.rows}x{grid.cols} grid: a panel would be "
            f"{right - left}x{bottom - top} pixels, and under {MIN_CELL} holds no face"
        )
    pad_x, pad_y = round((right - left) * INSET), round((bottom - top) * INSET)
    return Box(left + pad_x, top + pad_y, right - left - 2 * pad_x, bottom - top - 2 * pad_y)
