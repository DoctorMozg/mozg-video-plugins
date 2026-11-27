"""The lengths dvr-prepare reads out of probed facts, in seconds, frames and samples."""

from __future__ import annotations

import math
from fractions import Fraction

from dvrkit.probe import MediaFacts, Rate
from dvrkit.validate import require_positive, require_whole

HALF = Fraction(1, 2)


def picture_seconds(facts: MediaFacts) -> float | None:
    """The length of the picture stream, else of the container, as the probe's rules take it."""
    if facts.video is not None and facts.video.duration_s is not None:
        return facts.video.duration_s
    return facts.duration_s


def sound_seconds(facts: MediaFacts) -> float | None:
    """The length of the first sound stream, else of the container."""
    if facts.audio is not None and facts.audio.duration_s is not None:
        return facts.audio.duration_s
    return facts.duration_s


def samples_for(seconds: float, rate: int) -> int:
    """The whole number of samples that fill `seconds` at `rate`."""
    return round(require_positive(seconds, "seconds") * require_positive(rate, "rate"))


def _require_rate(fps: object) -> Rate:
    if not isinstance(fps, Rate):
        raise ValueError(f"fps must be a Rate, got {type(fps).__name__}")
    return fps


def retimed_frames(seconds: float, fps: Rate) -> int:
    """The frames `fps=` writes for a picture of `seconds`: length times rate, a half rounds up."""
    fps = _require_rate(fps)
    # The decimal ffprobe printed, so a length of exactly half a frame is not tipped below it.
    printed = Fraction(repr(require_positive(seconds, "seconds")))
    # ffmpeg writes at least one frame, even for a picture shorter than half of one.
    return max(1, math.floor(printed * fps.num / fps.den + HALF))


def retimed_samples(frames: int, fps: Rate, rate: int) -> int:
    """The samples at `rate` that last as long as `frames` frames of `fps`, to the nearest."""
    fps = _require_rate(fps)
    length = Fraction(require_whole(frames, "frames", least=1) * fps.den, fps.num)
    return math.floor(length * require_whole(rate, "rate", least=1) + HALF)
