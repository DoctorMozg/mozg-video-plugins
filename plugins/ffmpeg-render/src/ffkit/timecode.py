"""Frame counts for manifest seconds, and the exact rate a manifest's frame rate stands for."""

from __future__ import annotations

import math
from fractions import Fraction

# 23.976 stands for 24000/1001; this is the widest gap still read that way.
NTSC_TOLERANCE = 0.001


def exact_rate(fps: float) -> Fraction:
    """The rate as a fraction: 23.976 is 24000/1001, 29.97 is 30000/1001, 25.0 is 25."""
    if isinstance(fps, bool) or not isinstance(fps, int | float) or not 0 < fps < math.inf:
        raise ValueError(f"fps must be a positive finite number, got {fps!r}")
    nominal = round(fps)
    if fps == nominal:
        return Fraction(nominal)
    if nominal >= 1:
        ntsc = Fraction(nominal * 1000, 1001)
        if abs(fps - float(ntsc)) < NTSC_TOLERANCE:
            return ntsc
    # repr gives the decimal a person wrote, where Fraction(float) would give its binary noise.
    return Fraction(repr(float(fps)))


def whole_rate(fps: float) -> int:
    """The nearest whole rate, half up: what a manifest counts its frames in."""
    return max(1, math.floor(float(exact_rate(fps)) + 0.5))


def seconds_to_frames(seconds: float, fps: int | Fraction) -> int:
    """Frames for decimal seconds, halves up: round() takes ties to even and floats drift."""
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        raise ValueError(f"seconds must be a number, got {seconds!r}")
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"seconds must be finite and not negative, got {seconds!r}")
    exact = Fraction(seconds) if isinstance(seconds, int) else Fraction(repr(float(seconds)))
    return math.floor(exact * fps + Fraction(1, 2))


def frames_at(seconds: float, fps: int | Fraction) -> int:
    """Whole frames a stretch lasts; a shot lasts one at least."""
    return max(1, seconds_to_frames(seconds, fps))


def rate_text(rate: Fraction) -> str:
    """The rate as ffmpeg reads it: 24, or 24000/1001."""
    return str(rate.numerator) if rate.denominator == 1 else f"{rate.numerator}/{rate.denominator}"
