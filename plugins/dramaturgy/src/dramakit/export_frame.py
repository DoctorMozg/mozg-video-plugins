"""The picture size a brief asks for: the tier a video model is asked for, and the pixel size."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TIER = re.compile(r"(?P<short>[1-9][0-9]*)p")
_SIZE = re.compile(r"(?P<width>[1-9][0-9]*)x(?P<height>[1-9][0-9]*)")
_RATIO = re.compile(r"(?P<across>[1-9][0-9]*):(?P<down>[1-9][0-9]*)")


class FrameError(ValueError):
    """The brief gives no picture size; `field` is the part of the brief that has to change."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Frame:
    """The size of the picture in pixels."""

    width: int
    height: int
    # True where the size was worked out from a tier and a ratio, not asked in pixels or measured.
    derived: bool = field(default=False, compare=False)

    @property
    def tier(self) -> str:
        """The resolution as video models name it: the short side, such as 720p."""
        return f"{min(self.width, self.height)}p"


def frame_of(resolution: str, aspect_ratio: str) -> Frame:
    """The frame of a brief, from `1080x1920` as it stands or from `720p` and the aspect ratio."""
    size = _SIZE.fullmatch(resolution)
    if size is not None:
        return Frame(int(size["width"]), int(size["height"]))
    tier = _TIER.fullmatch(resolution)
    if tier is None:
        raise FrameError(
            "resolution",
            f"the resolution {resolution!r} is neither a size such as 1080x1920 nor a tier such "
            "as 720p",
        )
    ratio = _RATIO.fullmatch(aspect_ratio)
    if ratio is None:
        raise FrameError(
            "aspect_ratio",
            f"the aspect ratio {aspect_ratio!r} is not two whole numbers such as 9:16, which the "
            f"tier {resolution} needs to give the size",
        )
    short = int(tier["short"])
    across, down = int(ratio["across"]), int(ratio["down"])
    long = _even(short * max(across, down) / min(across, down))
    if across <= down:
        return Frame(short, long, derived=True)
    return Frame(long, short, derived=True)


def _even(pixels: float) -> int:
    """The nearest even number, which is what a video frame needs."""
    return 2 * round(pixels / 2)
