"""Where text landed in a rendered still: boxes of its lines and of one color on a dark plate."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, fields

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from dvrkit.geometry import Rect
from dvrkit.validate import is_whole, require_size

logger = logging.getLogger(__name__)

Pixels = NDArray[np.uint8]
Mask = NDArray[np.bool_]
_PathLike = str | os.PathLike[str]

# Anti-aliased edges stay below this, so the boxes are those of the solid part of the glyphs.
BRIGHT_MIN = 200
LINE_GAP_PX = 20
# Beyond 256 either way a comparison on 8-bit channels cannot change: more is a mistake,
# such as a 16-bit level.
_THRESHOLD_LIMIT = 256


@dataclass(frozen=True)
class ColorKey:
    """Picks a text color: red > red_min, green > green_min, blue < blue_max and
    red - blue > red_over_blue; every comparison is strict."""

    red_min: int
    green_min: int
    blue_max: int
    red_over_blue: int

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if not is_whole(value) or not -_THRESHOLD_LIMIT <= value <= _THRESHOLD_LIMIT:
                raise ValueError(
                    f"color key {field.name} must be a whole number from -{_THRESHOLD_LIMIT} "
                    f"to {_THRESHOLD_LIMIT}, got {value!r}"
                )


# Text yellow of about (255, 211, 33); its edges keep the hue and lose green and brightness.
# The blue ceiling never binds here: red minus blue above 140 already keeps blue below 115.
YELLOW = ColorKey(red_min=200, green_min=100, blue_max=120, red_over_blue=140)


def load_rgb(path: _PathLike, size: tuple[int, int]) -> Pixels:
    """A still as 8-bit RGB; it must be a whole frame of `size` (width, height).
    An alpha channel is dropped and samples wider than 8 bits are refused."""
    if not isinstance(path, (str, os.PathLike)):
        raise ValueError(f"path must be a str or a Path, got {_describe(path)}")
    width, height = require_size(size)
    try:
        return _read_still(path, width, height)
    except ValueError as error:
        logger.error("still refused: %s", error)
        raise


def require_still(pixels: Pixels) -> None:
    """Refuses anything but a non-empty height x width x 3 array of 8-bit values."""
    if (
        not isinstance(pixels, np.ndarray)
        or pixels.dtype != np.uint8
        or pixels.ndim != 3
        or pixels.shape[2] != 3
        or pixels.size == 0
    ):
        raise ValueError(
            f"a still is a uint8 array of height x width x 3 pixels, got {_describe(pixels)}"
        )


def bright(pixels: Pixels) -> Mask:
    """White and yellow text alike; the black outline and shadow vanish on a black plate."""
    require_still(pixels)
    return np.asarray(pixels.max(axis=2) > BRIGHT_MIN)


def key_mask(pixels: Pixels, key: ColorKey) -> Mask:
    """The pixels that pass every threshold of the key."""
    require_still(pixels)
    if not isinstance(key, ColorKey):
        raise ValueError(f"key must be a ColorKey, got {_describe(key)}")
    # Signed, because red minus blue goes negative and unsigned bytes would wrap around.
    red, green, blue = (pixels[..., channel].astype(np.int16) for channel in range(3))
    return np.asarray(
        (red > key.red_min)
        & (green > key.green_min)
        & (blue < key.blue_max)
        & (red - blue > key.red_over_blue)
    )


def yellow(pixels: Pixels) -> Mask:
    """The solid yellow of the text, without the anti-aliased edge."""
    return key_mask(pixels, YELLOW)


def bounds(mask: Mask) -> Rect | None:
    """The box around every set pixel, or None when the mask is empty."""
    _require_mask(mask)
    rows, cols = np.nonzero(mask)
    if rows.size == 0:
        return None
    return Rect(float(cols.min()), float(rows.min()), float(cols.max()) + 1, float(rows.max()) + 1)


def lines(mask: Mask, gap: int = LINE_GAP_PX) -> list[Rect]:
    """Boxes of the text lines, top to bottom: the rows with ink, split where more than `gap`
    consecutive rows are empty."""
    if not is_whole(gap) or gap < 0:
        raise ValueError(f"gap must be a whole number of rows, 0 or more, got {gap!r}")
    _require_mask(mask)
    rows = np.flatnonzero(mask.any(axis=1))
    if rows.size == 0:
        return []
    found = []
    # Inked rows with `gap` empty rows between them are gap + 1 apart; int() so that a small
    # numpy integer cannot wrap around on the + 1.
    split_over = int(gap) + 1
    for run in np.split(rows, np.flatnonzero(np.diff(rows) > split_over) + 1):
        top, bottom = int(run[0]), int(run[-1]) + 1
        cols = np.flatnonzero(mask[top:bottom].any(axis=0))
        found.append(Rect(float(cols[0]), float(top), float(cols[-1]) + 1, float(bottom)))
    return found


def _read_still(path: _PathLike, width: int, height: int) -> Pixels:
    mode, pixels = _decode(path)
    if _is_wide(mode):
        # Measured with Pillow 12: 16-bit gray (I;16), 32-bit integer (I) and float (F) stills
        # all come out of convert("RGB") clipped to 255, so they would read as white.
        raise ValueError(
            f"{path} holds {mode} samples, wider than 8 bits, which Pillow clips to white; "
            "export an 8-bit RGB still"
        )
    found_height, found_width = pixels.shape[:2]
    if (found_width, found_height) != (width, height):
        raise ValueError(f"{path} is {found_width}x{found_height}, not {width}x{height}")
    logger.debug("read the still %s: %s, %dx%d", path, mode, width, height)
    return pixels


def _decode(path: _PathLike) -> tuple[str, Pixels]:
    try:
        with Image.open(path) as image:
            return image.mode, np.asarray(image.convert("RGB"), dtype=np.uint8)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ValueError(f"cannot read the still {path}: {error}") from error


def _is_wide(mode: str) -> bool:
    # The array view of a 1x1 image gives the sample type of any mode, so no list of modes is kept.
    return np.asarray(Image.new(mode, (1, 1))).dtype.itemsize > 1


def _require_mask(mask: Mask) -> None:
    if not isinstance(mask, np.ndarray) or mask.ndim != 2:
        raise ValueError(f"a mask is a height x width array, got {_describe(mask)}")


def _describe(value: object) -> str:
    if isinstance(value, np.ndarray):
        return f"{value.dtype} array of shape {value.shape}"
    return type(value).__name__
