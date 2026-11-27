"""Colour maths in pure Python: sRGB and CIE Lab, skin detection, and the Reinhard mean and
standard-deviation transfer. Pixels are (r, g, b) in 0..1 with the gamma of the picture.

Video is bt709 and sRGB is close to it in primaries and white point; its transfer curve differs
in the darks. The shortcut is a heuristic: it ranks colours well enough to match shots and is
not a colorimetric conversion."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

Rgb = tuple[float, float, float]
Lab = tuple[float, float, float]

# Rec. 709 luma weights.
LUMA_WEIGHTS = (0.2126, 0.7152, 0.0722)

# D65 white of sRGB, and the matrices of sRGB primaries.
WHITE = (0.95047, 1.0, 1.08883)
_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
_FROM_XYZ = (
    (3.2404542, -1.5371385, -0.4985314),
    (-0.9692660, 1.8760108, 0.0415560),
    (0.0556434, -0.2040259, 1.0572252),
)
_EPS = 216 / 24389
_KAPPA = 24389 / 27

# Skin: the Lab hue wedge and chroma band that the research names. HEURISTIC values.
SKIN_HUE = (30.0, 70.0)
SKIN_CHROMA = (10.0, 45.0)
# Outside the wedge the skin weight falls to zero over this many degrees and chroma units.
SKIN_HUE_FEATHER = 10.0
SKIN_CHROMA_FEATHER = 8.0
# Clamps of the transfer. HEURISTIC values from the research.
STD_RATIO_RANGE = (0.8, 1.25)
LUMA_SHIFT_LIMIT = 6.0
DEFAULT_STRENGTH = 0.6
# How much of the transfer is kept on a skin-coloured lattice point at full skin weight.
SKIN_KEEP = 0.3
# Where the soft limit starts to squeeze a channel towards the edges of range, from the top and
# (mirrored) the bottom. HEURISTIC value.
KNEE = 0.9


def _decode(value: float) -> float:
    value = min(1.0, max(0.0, value))
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _encode(value: float, *, clip: bool = True) -> float:
    if clip:
        value = min(1.0, max(0.0, value))
    sign, value = (-1.0, -value) if value < 0 else (1.0, value)
    return sign * (value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055)


def _soft_limit(source: float, moved: float) -> float:
    """Past the knee (or the source, if it lies beyond) a push towards 0 or 1 is squeezed into the
    room left, so order is kept and a channel that started inside never leaves 0..1."""
    if moved > source:
        start = max(KNEE, source)
        edge = 1.0
    else:
        start = min(1.0 - KNEE, source)
        edge = 0.0
    room = abs(edge - start)
    if room == 0.0:
        return source
    excess = (moved - start) / (edge - start)
    if excess <= 0.0:
        return moved
    return start + (edge - start) * excess / (1.0 + excess)


def _f(t: float) -> float:
    return t ** (1 / 3) if t > _EPS else (_KAPPA * t + 16) / 116


def _f_inverse(t: float) -> float:
    cube = t**3
    return cube if cube > _EPS else (116 * t - 16) / _KAPPA


def rgb_to_lab(rgb: Rgb) -> Lab:
    r, g, b = (_decode(each) for each in rgb)
    xyz = [row[0] * r + row[1] * g + row[2] * b for row in _TO_XYZ]
    fx, fy, fz = (_f(value / white) for value, white in zip(xyz, WHITE, strict=True))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def lab_to_rgb(lab: Lab, *, clip: bool = True) -> Rgb:
    """Clipped into 0..1 unless `clip` is off: a colour outside the sRGB gamut lands on its edge."""
    lightness, a, b = lab
    fy = (lightness + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    xyz = [_f_inverse(each) * white for each, white in zip((fx, fy, fz), WHITE, strict=True)]
    linear = [row[0] * xyz[0] + row[1] * xyz[1] + row[2] * xyz[2] for row in _FROM_XYZ]
    r, g, b2 = (_encode(each, clip=clip) for each in linear)
    return r, g, b2


def hue_chroma(lab: Lab) -> tuple[float, float]:
    """Hue in degrees 0..360 and chroma of a Lab colour."""
    return math.degrees(math.atan2(lab[2], lab[1])) % 360.0, math.hypot(lab[1], lab[2])


def _band_weight(value: float, low: float, high: float, feather: float) -> float:
    if low <= value <= high:
        return 1.0
    gap = low - value if value < low else value - high
    return max(0.0, 1.0 - gap / feather)


def skin_weight(lab: Lab) -> float:
    """1 inside the skin wedge, falling to 0 across the feather around it."""
    hue, chroma = hue_chroma(lab)
    return _band_weight(hue, *SKIN_HUE, SKIN_HUE_FEATHER) * _band_weight(
        chroma, *SKIN_CHROMA, SKIN_CHROMA_FEATHER
    )


def is_skin(lab: Lab) -> bool:
    hue, chroma = hue_chroma(lab)
    return SKIN_HUE[0] <= hue <= SKIN_HUE[1] and SKIN_CHROMA[0] <= chroma <= SKIN_CHROMA[1]


@dataclass(frozen=True)
class LabStats:
    """Mean and standard deviation of L*, a* and b*, over `count` pixels."""

    mean: Lab
    std: Lab
    count: int
    skin_excluded: bool


def lab_stats(pixels: Iterable[Rgb], *, exclude_skin: bool = True) -> LabStats:
    """Statistics of the pixels; skin pixels are left out unless that would leave (almost)
    nothing, in which case all pixels count and `skin_excluded` says so."""
    labs = [rgb_to_lab(pixel) for pixel in pixels]
    if not labs:
        raise ValueError("lab_stats needs at least one pixel")
    kept = [lab for lab in labs if not is_skin(lab)] if exclude_skin else labs
    used_exclusion = exclude_skin and len(kept) >= max(1, len(labs) // 50)
    chosen = kept if used_exclusion else labs
    count = len(chosen)
    mean = tuple(sum(lab[i] for lab in chosen) / count for i in range(3))
    std = tuple(math.sqrt(sum((lab[i] - mean[i]) ** 2 for lab in chosen) / count) for i in range(3))
    return LabStats((mean[0], mean[1], mean[2]), (std[0], std[1], std[2]), count, used_exclusion)


def delta_e(first: Lab, second: Lab) -> float:
    """CIE76: the straight distance in Lab. A heuristic stand-in for the finer 2000 formula."""
    return math.dist(first, second)


@dataclass(frozen=True)
class ReinhardTransfer:
    """Moves the colours of a source towards a target by mean and standard deviation in Lab,
    with the clamps of the research. `strength` 0 leaves a colour alone, 1 applies it whole."""

    ratio: Lab
    shift: Lab
    centre: Lab
    strength: float = DEFAULT_STRENGTH

    @classmethod
    def between(
        cls, source: LabStats, target: LabStats, strength: float = DEFAULT_STRENGTH
    ) -> ReinhardTransfer:
        if not 0.0 <= strength <= 1.0:
            raise ValueError(f"strength must lie in 0..1, got {strength}")
        low, high = STD_RATIO_RANGE
        ratio = tuple(
            1.0 if src < 1e-6 else min(high, max(low, tgt / src))
            for src, tgt in zip(source.std, target.std, strict=True)
        )
        shift = [tgt - src for src, tgt in zip(source.mean, target.mean, strict=True)]
        shift[0] = min(LUMA_SHIFT_LIMIT, max(-LUMA_SHIFT_LIMIT, shift[0]))
        return cls(
            (ratio[0], ratio[1], ratio[2]), (shift[0], shift[1], shift[2]), source.mean, strength
        )

    def lab(self, lab: Lab) -> Lab:
        """The transferred colour, with the strength lowered on skin-coloured points."""
        keep = self.strength * (1 - (1 - SKIN_KEEP) * skin_weight(lab))
        moved = tuple(
            (value - centre) * ratio + centre + shift
            for value, centre, ratio, shift in zip(
                lab, self.centre, self.ratio, self.shift, strict=True
            )
        )
        return (
            lab[0] + keep * (moved[0] - lab[0]),
            lab[1] + keep * (moved[1] - lab[1]),
            lab[2] + keep * (moved[2] - lab[2]),
        )

    def rgb(self, rgb: Rgb) -> Rgb:
        """The transferred colour; a channel never leaves 0..1 when its source was inside, and
        approaches an edge along a soft curve instead of piling up on it."""
        moved = lab_to_rgb(self.lab(rgb_to_lab(rgb)), clip=False)
        return (
            _soft_limit(rgb[0], moved[0]),
            _soft_limit(rgb[1], moved[1]),
            _soft_limit(rgb[2], moved[2]),
        )


def mean_lab(pixels: Sequence[Rgb], *, exclude_skin: bool = True) -> Lab:
    return lab_stats(pixels, exclude_skin=exclude_skin).mean
