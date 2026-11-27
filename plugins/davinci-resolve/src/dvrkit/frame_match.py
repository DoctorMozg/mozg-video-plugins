"""Picks frames out of a clip by number, so a frame read back is the one that was asked for."""

from __future__ import annotations

from collections.abc import Iterable

from dvrkit.validate import is_whole


def frame_filter(indices: Iterable[int]) -> str:
    """Filters that pick exactly these frames by number; -ss seeks by time and was a frame off."""
    selector = "+".join(f"eq(n\\,{number})" for number in _frame_numbers(indices))
    # setpts lays the picked frames back to back, so the muxer has no gap to fill with copies and
    # needs neither -vsync (gone from FFmpeg master) nor -fps_mode (ffmpeg 5.1 and later).
    return f"select='{selector}',setpts=N/FRAME_RATE/TB"


def _frame_numbers(indices: Iterable[int]) -> list[int]:
    try:
        numbers = list(indices)
    except TypeError:
        raise ValueError(
            f"frame numbers must be a list of whole numbers, got {indices!r}"
        ) from None
    if not numbers:
        raise ValueError("frame numbers must not be empty")
    for number in numbers:
        if not is_whole(number):
            raise ValueError(f"frame numbers must be whole numbers, got {number!r}")
        if number < 0:
            raise ValueError(f"frame numbers cannot be negative, got {number}")
    return sorted({int(number) for number in numbers})
