"""Numbers read off a rendered still that tell a graded picture from a broken one (0-255 scale)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from dvrkit.ink import Pixels, require_still

# Rec. 709 luma weights on the encoded values of the file; the limits below are on that scale.
LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722])
# A channel this high has lost its texture to the display's white.
CLIP_LEVEL = 250
SHADOW_SHARE = 25
# A speck is this much brighter than the median of its 5x5 neighborhood, which is itself dark:
# black mapped to white looked so.
SPECK_STEP = 90
SPECK_SURROUND_MAX = 60
SPECK_WINDOW = 5


# The encoded values are read as sRGB, whose primaries and white are Rec. 709's; that a master's
# own transfer reads so is UNTESTED.
SRGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
D65_WHITE = np.array([0.95047, 1.0, 1.08883])
_LAB_EDGE = 6 / 29


@dataclass(frozen=True)
class PictureStats:
    """The four numbers that describe one picture."""

    mean_luma: float
    clipped_percent: float
    shadow_chroma: float
    specks: int


def luma(pixels: Pixels) -> NDArray[np.float64]:
    """The luma of every pixel on the 0 to 255 scale."""
    require_still(pixels)
    return np.asarray(pixels @ LUMA_WEIGHTS)


def clipped_percent(pixels: Pixels) -> float:
    """Share of pixels with any channel at the display's white, in percent."""
    require_still(pixels)
    return float((pixels.max(axis=2) >= CLIP_LEVEL).mean() * 100)


def shadow_chroma(pixels: Pixels) -> float:
    """How colored the darkest quarter is, as the spread between its strongest and weakest
    channel; ties at the edge count in."""
    values = luma(pixels)
    shadows = values <= np.percentile(values, SHADOW_SHARE)
    spread = pixels.max(axis=2) - pixels.min(axis=2)
    return float(spread[shadows].mean())


def specks(pixels: Pixels) -> int:
    """Pixels far brighter than a dark surrounding; a bright line one pixel wide counts too,
    as it has no neighbors to its level."""
    # Imported here, so that the luma alone needs numpy and not scipy.
    from scipy.ndimage import median_filter

    values = luma(pixels)
    surround = median_filter(values, size=SPECK_WINDOW)
    return int(((values - surround > SPECK_STEP) & (surround < SPECK_SURROUND_MAX)).sum())


def measure(pixels: Pixels) -> PictureStats:
    """All four numbers of one picture."""
    return PictureStats(
        mean_luma=float(luma(pixels).mean()),
        clipped_percent=clipped_percent(pixels),
        shadow_chroma=shadow_chroma(pixels),
        specks=specks(pixels),
    )


def lab(pixels: Pixels) -> NDArray[np.float64]:
    """CIE L*a*b* of every pixel under D65, one row per pixel."""
    require_still(pixels)
    encoded = pixels.reshape(-1, 3) / 255.0
    linear = np.where(encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4)
    xyz = (linear @ SRGB_TO_XYZ.T) / D65_WHITE
    f = np.where(xyz > _LAB_EDGE**3, np.cbrt(xyz), xyz / (3 * _LAB_EDGE**2) + 4 / 29)
    return np.stack(
        [116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], axis=1
    )


def saturation(pixels: Pixels) -> NDArray[np.float64]:
    """HSV saturation of every pixel, 0 to 1; a black pixel has none."""
    require_still(pixels)
    top = pixels.max(axis=2).astype(np.float64)
    spread = top - pixels.min(axis=2)
    return np.asarray(np.divide(spread, top, out=np.zeros_like(top), where=top > 0))
