"""Measures whether a drawn view of a place moved the camera away from its base plate."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dramakit.errors import DramaError
from dramakit.image_crop import TOOL_TIMEOUT_S
from dramakit.mediarun import ToolError, run_tool, stderr_tail

LOG = logging.getLogger(__name__)

GRID = 32
# Two pictures of one camera correlated 0.98 (as it was) and 0.997 (mirrored) on the two views of
# a live check, and an unrelated picture -0.36. How a view that did move correlates is UNTESTED.
UNMOVED_AT = 0.9

GreyReader = Callable[[Path], bytes]


class Verdict(StrEnum):
    MOVED = "moved"
    UNMOVED = "unmoved"
    MIRRORED = "mirrored"


@dataclass(frozen=True)
class Similarity:
    """How alike a view and its base plate are, as they are and as the plate looks mirrored."""

    as_is: float
    mirrored: float
    threshold: float

    @property
    def verdict(self) -> Verdict:
        if self.as_is >= self.threshold:
            return Verdict.UNMOVED
        if self.mirrored >= self.threshold:
            return Verdict.MIRRORED
        return Verdict.MOVED

    def text(self) -> str:
        return (
            f"{self.verdict.value}: correlation {self.as_is:.3f} as it is and {self.mirrored:.3f} "
            f"mirrored, the view counts as the same camera from {self.threshold:g}"
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict.value,
            "as_is": round(self.as_is, 4),
            "mirrored": round(self.mirrored, 4),
            "threshold": self.threshold,
        }


def ffmpeg_grey(path: Path) -> bytes:
    """The picture squeezed to a grid of grey pixels, row by row."""
    if not path.is_file():
        raise DramaError(f"cannot read {path}: there is no such file")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path)]
    command += ["-vf", f"scale={GRID}:{GRID},format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    try:
        done = run_tool(command, TOOL_TIMEOUT_S)
    except ToolError as error:
        raise DramaError(f"cannot read {path}: {error}") from error
    if len(done.stdout) != GRID * GRID:
        said = stderr_tail(done.stderr_text)[:160]
        raise DramaError(f"cannot read {path} as a picture: ffmpeg said {said or 'nothing'}")
    return done.stdout


def compare(
    base: Path, view: Path, read: GreyReader = ffmpeg_grey, threshold: float = UNMOVED_AT
) -> Similarity:
    """Correlates the two pictures; a flat picture has nothing to compare and is refused."""
    if not -1.0 < threshold <= 1.0:
        raise ValueError(f"the threshold must lie in (-1, 1], not {threshold}")
    plate, drawn = read(base), read(view)
    if len(plate) != len(drawn):
        raise DramaError(f"{base} and {view} were not read to the same size")
    for grid, name in ((plate, base), (drawn, view)):
        if len(set(grid)) == 1:
            raise DramaError(f"{name} is one flat grey, so it cannot be compared")
    similarity = Similarity(
        _correlation(plate, drawn), _correlation(_flipped(plate), drawn), threshold
    )
    LOG.info("view %s against %s: %s", view.name, base.name, similarity.text())
    return similarity


def _flipped(grid: bytes) -> bytes:
    rows = [grid[start : start + GRID] for start in range(0, len(grid), GRID)]
    return b"".join(row[::-1] for row in rows)


def _correlation(first: bytes, second: bytes) -> float:
    count = len(first)
    mean_first, mean_second = sum(first) / count, sum(second) / count
    spread_first = math.sqrt(sum((a - mean_first) ** 2 for a in first))
    spread_second = math.sqrt(sum((b - mean_second) ** 2 for b in second))
    together = sum((a - mean_first) * (b - mean_second) for a, b in zip(first, second, strict=True))
    return together / (spread_first * spread_second)
