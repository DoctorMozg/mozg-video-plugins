"""The skin of a face in CIELAB a*/b*, and how far it drifts through a file; display only."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from falkit.estimate_render import JsonObject
from falkit.face_frames import CHANNELS, ColourFrame
from falkit.face_models import FaceBox

# The patch between the eyes and the mouth corners, inset so eyes, brows and lips stay out.
# Its bounds were read on one photo only (UNTESTED); no verdict reads the colour.
ACROSS = (0.15, 0.85)
DOWN = (0.3, 0.9)
GRID = 8
# The faces of a take's first second are its own baseline; a turn after that is drift.
FIRST_FACES_S = 1.0
_DIGITS = 1
# sRGB primaries to CIE XYZ under D65, and the D65 white (IEC 61966-2-1).
_TO_XYZ = (
    (0.4124564, 0.3575761, 0.1804375),
    (0.2126729, 0.7151522, 0.0721750),
    (0.0193339, 0.1191920, 0.9503041),
)
_WHITE = (0.95047, 1.0, 1.08883)
_EPSILON = (6 / 29) ** 3


@dataclass(frozen=True)
class Skin:
    """The median a* and b* of a face's skin patch."""

    a: float
    b: float

    def distance(self, other: Skin) -> float:
        return math.hypot(self.a - other.a, self.b - other.b)


def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _f(ratio: float) -> float:
    return ratio ** (1 / 3) if ratio > _EPSILON else ratio / (3 * (6 / 29) ** 2) + 4 / 29


def lab_of(blue: int, green: int, red: int) -> tuple[float, float, float]:
    """CIELAB of one 8-bit sRGB pixel given in OpenCV's order."""
    rgb = (_linear(red), _linear(green), _linear(blue))
    x, y, z = (
        sum(weight * value for weight, value in zip(row, rgb, strict=True)) for row in _TO_XYZ
    )
    fx, fy, fz = (_f(value / white) for value, white in zip((x, y, z), _WHITE, strict=True))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _steps(span: tuple[float, float]) -> list[float]:
    low, high = span
    return [low + (high - low) * place / (GRID - 1) for place in range(GRID)]


def face_skin(frame: ColourFrame, box: FaceBox) -> Skin | None:
    """The patch follows the eyes and mouth corners, so a tilted head keeps it on the face."""
    right_eye, left_eye, _, right_mouth, left_mouth = box.points
    a_values: list[float] = []
    b_values: list[float] = []
    for down in _steps(DOWN):
        for across in _steps(ACROSS):
            top = [e + across * (f - e) for e, f in zip(right_eye, left_eye, strict=True)]
            low = [e + across * (f - e) for e, f in zip(right_mouth, left_mouth, strict=True)]
            x, y = (round(t + down * (u - t)) for t, u in zip(top, low, strict=True))
            if not (0 <= x < frame.width and 0 <= y < frame.height):
                continue
            at = (y * frame.width + x) * CHANNELS
            blue, green, red = frame.pixels[at : at + CHANNELS]
            _, a, b = lab_of(blue, green, red)
            a_values.append(a)
            b_values.append(b)
    # A face cut by the frame's edge shows too little of its skin to read.
    if len(a_values) < GRID * GRID // 2:
        return None
    return Skin(median(a_values), median(b_values))


def skin_entry(found: Sequence[tuple[float, Skin]], sheet: Sequence[Skin]) -> JsonObject | None:
    """The `skin` of one face entry from its samples' times and skins, against the sheet's crops."""
    if not found:
        return None
    middle = Skin(median(skin.a for _, skin in found), median(skin.b for _, skin in found))
    entry: JsonObject = {"a": round(middle.a, _DIGITS), "b": round(middle.b, _DIGITS)}
    times = sorted({seconds for seconds, _ in found})
    if len(times) > 1:
        first = [skin for seconds, skin in found if seconds < times[0] + FIRST_FACES_S]
        own = Skin(median(skin.a for skin in first), median(skin.b for skin in first))
        entry["drift"] = round(max(own.distance(skin) for _, skin in found), _DIGITS)
    if sheet:
        crops = Skin(median(skin.a for skin in sheet), median(skin.b for skin in sheet))
        entry["sheet_drift"] = round(middle.distance(crops), _DIGITS)
    return entry
