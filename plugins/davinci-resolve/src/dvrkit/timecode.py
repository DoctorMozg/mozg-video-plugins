"""Frame numbers and non-drop timecodes at a frame rate the caller names."""

from __future__ import annotations

import math
import re
from fractions import Fraction

# [0-9] and not \d: \d also takes the digits of other scripts, which int() would read as numbers.
_TIMECODE = re.compile(r"([0-9]{2}):([0-9]{2}):([0-9]{2}):([0-9]{2})")
_DROP_FRAME = re.compile(r"[0-9]{2}:[0-9]{2}:[0-9]{2};[0-9]{2}")
MAX_HOURS = 99
# Resolve states 23.976 where the rate is 24000/1001; this is the widest gap still read that way.
NTSC_TOLERANCE = 0.001


def _require_fps(fps: int) -> None:
    # Timecode counts whole frames per second: 23.976 counts in 24, so a float is a mistake.
    # bool is an int to isinstance, so True would pass for 1 fps.
    if isinstance(fps, bool) or not isinstance(fps, int) or fps < 1:
        raise ValueError(f"fps must be a whole number of frames per second, got {fps!r}")


def _require_rate(fps: float) -> float:
    if isinstance(fps, bool) or not isinstance(fps, int | float) or not 0 < fps < math.inf:
        raise ValueError(f"fps must be a positive finite number, got {fps!r}")
    return fps


def whole_rate(fps: float) -> int:
    """The nearest whole rate, half up: what a manifest's rate counts frames in."""
    return max(1, math.floor(_require_rate(fps) + 0.5))


def exact_rate(fps: float) -> Fraction:
    """The rate as a fraction: 23.976 is 24000/1001, 29.97 is 30000/1001, 25.0 is 25."""
    nominal = round(_require_rate(fps))
    if fps == nominal:
        return Fraction(nominal)
    if nominal >= 1:
        ntsc = Fraction(nominal * 1000, 1001)
        if abs(fps - float(ntsc)) < NTSC_TOLERANCE:
            return ntsc
    # repr gives the decimal a person wrote, where Fraction(float) would give its binary noise.
    return Fraction(repr(float(fps)))


def to_frames(timecode: str, fps: int) -> int:
    """HH:MM:SS:FF as an absolute frame count; the frame field must exist at this rate."""
    _require_fps(fps)
    found = _TIMECODE.fullmatch(timecode)
    if found is None:
        hint = "; drop-frame timecodes are not supported" if _DROP_FRAME.fullmatch(timecode) else ""
        raise ValueError(f"timecode must look like 01:00:00:00, got {timecode!r}{hint}")
    hours, minutes, seconds, frames = (int(part) for part in found.groups())
    if minutes > 59 or seconds > 59 or frames >= fps:
        raise ValueError(f"{timecode!r} is not a timecode at {fps} fps")
    return ((hours * 60 + minutes) * 60 + seconds) * fps + frames


def to_timecode(frames: int, fps: int) -> str:
    """The non-drop timecode of an absolute frame count."""
    _require_fps(fps)
    if frames < 0:
        raise ValueError(f"a frame count cannot be negative, got {frames}")
    seconds, ff = divmod(frames, fps)
    minutes, ss = divmod(seconds, 60)
    hours, mm = divmod(minutes, 60)
    if hours > MAX_HOURS:
        raise ValueError(f"{frames} frames do not fit a two-digit hour at {fps} fps")
    return f"{hours:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def seconds_to_frames(seconds: float, fps: int) -> int:
    """Frames for decimal seconds, halves up: round() takes ties to even and floats drift."""
    _require_fps(fps)
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        raise ValueError(f"seconds must be an int or a float, got {seconds!r}")
    if isinstance(seconds, float) and not math.isfinite(seconds):
        raise ValueError(f"seconds must be finite, got {seconds!r}")
    if seconds < 0:
        raise ValueError(f"seconds cannot be negative, got {seconds!r}")
    if seconds >= (MAX_HOURS + 1) * 3600:
        raise ValueError(f"{seconds!r} seconds do not fit a two-digit hour")
    # repr gives the decimal a person wrote; float() first, since repr(np.float64(0.35))
    # is 'np.float64(0.35)' in numpy 2.
    exact = Fraction(seconds) if isinstance(seconds, int) else Fraction(repr(float(seconds)))
    return math.floor(exact * fps + Fraction(1, 2))
