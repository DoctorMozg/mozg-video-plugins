"""Renders a scene as masks, one pane per target side by side, and reads each frame's panes:
how many of a pane's pixels are white, and the box around them."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TypeVar

from animkit.errors import AnimError
from animkit.graphics import DATA, GraphicsRenderer, PageJob
from animkit.mediarun import ToolError, run_tool
from animkit.scene_model import Scene

LOG = logging.getLogger(__name__)

MASK_PAGE = DATA / "stage_mask.html"
# Each pane is at most this wide; a share or a box needs coverage, not detail.
PANE_WIDTH = 320
SHORTEST_STEP_S, LONGEST_STEP_S = 1 / 48, 2.0
READ_TIMEOUT_S = 600.0
_WHITE = bytes(255 if value > 127 else 0 for value in range(256))

TResult = TypeVar("TResult")
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Pane:
    """One mask: the target white, the rest black or hidden (solo), its children too (subtree),
    or only a dot of `pivot` scene units on the target's pivot."""

    target: str
    solo: bool = False
    subtree: bool = False
    pivot: float = 0.0

    def param(self, index: int) -> dict[str, object]:
        """The mask as the stage reads it; the scope keeps its ids apart from other panes'."""
        return {"target": self.target, "solo": self.solo, "subtree": self.subtree,
                "pivot": self.pivot, "scope": f"p{index}-"}  # fmt: skip


@dataclass(frozen=True)
class MaskFrame:
    """The panes of one frame, each `width` x `height` bytes of 0 or 255, row by row."""

    width: int
    height: int
    panes: tuple[bytes, ...]

    def count(self, pane: int) -> int:
        return self.panes[pane].count(255)

    def box(self, pane: int) -> Box | None:
        """Left, top, right and bottom of the white pixels, right and bottom exclusive."""
        pixels, width = self.panes[pane], self.width
        rows = [y for y in range(self.height) if pixels.find(255, y * width, (y + 1) * width) >= 0]
        if not rows:
            return None
        left = min(pixels.find(255, y * width, (y + 1) * width) - y * width for y in rows)
        right = max(pixels.rfind(255, y * width, (y + 1) * width) - y * width for y in rows)
        return left, rows[0], right + 1, rows[-1] + 1

    def farthest(self, pane: int, x: float, y: float) -> tuple[int, int] | None:
        """The white pixel farthest from (x, y); in each row it is one of the row's two ends."""
        pixels, width = self.panes[pane], self.width
        ends = []
        for row in range(self.height):
            first = pixels.find(255, row * width, (row + 1) * width)
            if first >= 0:
                last = pixels.rfind(255, row * width, (row + 1) * width)
                ends += [(first - row * width, row), (last - row * width, row)]
        if not ends:
            return None
        return max(ends, key=lambda end: (end[0] - x) ** 2 + (end[1] - y) ** 2)


class MaskRender:
    def __init__(self, graphics: GraphicsRenderer | None = None) -> None:
        self._graphics = graphics or GraphicsRenderer()

    @staticmethod
    def pane_size(scene: Scene) -> tuple[int, int]:
        scale = min(1.0, PANE_WIDTH / scene.size[0])
        width, height = (max(2, round(side * scale / 2) * 2) for side in scene.size)
        return width, height

    def read(
        self,
        scene: Scene,
        panes: Sequence[Pane],
        step_s: float,
        reduce: Callable[[MaskFrame], TResult],
    ) -> tuple[float, list[TResult]]:
        """Renders the panes at every step of the scene and reduces each frame as it is read;
        returns the step as rendered and one result per step."""
        if not SHORTEST_STEP_S <= step_s <= LONGEST_STEP_S:
            raise AnimError(
                f"the step is {SHORTEST_STEP_S:.3f} to {LONGEST_STEP_S:g} s, got {step_s:g}"
            )
        if not panes:
            raise AnimError("a mask render needs at least one pane")
        width, height = self.pane_size(scene)
        rate = Fraction(1) / Fraction(step_s).limit_denominator(1000)
        masks = [pane.param(index) for index, pane in enumerate(panes)]
        params = {"scene": scene.page_params(), "panes": masks, "width": width, "height": height}
        job = PageJob(
            MASK_PAGE,
            (len(panes) * width, height),
            rate,
            scene.duration_s,
            params,
            mounts=scene.mounts(),
        )
        with tempfile.TemporaryDirectory(prefix="animkit-mask-") as folder:
            mask = self._graphics.render(job, Path(folder) / "mask.mov").path
            shape = (width, height, len(panes))
            results = _reduced(mask, Path(folder) / "mask.gray", shape, reduce)
        LOG.info("%d pane(s), %d steps of %g s read", len(panes), len(results), float(1 / rate))
        return float(1 / rate), results


def _reduced(
    mask: Path,
    raw: Path,
    shape: tuple[int, int, int],
    reduce: Callable[[MaskFrame], TResult],
) -> list[TResult]:
    try:
        run_tool(["ffmpeg", "-nostdin", "-v", "error", "-i", str(mask), "-f", "rawvideo",
                  "-pix_fmt", "gray", str(raw)], READ_TIMEOUT_S)  # fmt: skip
    except ToolError as error:
        raise AnimError(f"the mask render {mask} cannot be read: {error}") from error
    width, height, count = shape
    row, size = width * count, width * count * height
    results = []
    with raw.open("rb") as handle:
        while len(chunk := handle.read(size)) == size:
            white = chunk.translate(_WHITE)
            panes = tuple(
                b"".join(white[r + i * width : r + (i + 1) * width] for r in range(0, size, row))
                for i in range(count)
            )
            results.append(reduce(MaskFrame(width, height, panes)))
    return results
