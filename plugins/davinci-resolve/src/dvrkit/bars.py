"""Counts of bars and beats, and the length of whole-bar sections in milliseconds."""

from __future__ import annotations

import math
from collections.abc import Sequence

from dvrkit.validate import (
    is_number,
    require_positive,
    require_whole,
    shown,
)

# 4/4 is the common meter; a piece in 3/4 or 6/8 passes its own count.
DEFAULT_BEATS_PER_BAR = 4


def require_list(value: object, name: str) -> list[object]:
    """The items of a list, tuple or other sequence, which is never a text, as a new list."""
    if not isinstance(value, Sequence) or isinstance(value, str | bytes | bytearray):
        raise ValueError(f"{name} must be a list or tuple, got {shown(value)}")
    return list(value)


def require_count(value: object, name: str) -> int:
    """A count of bars, beats or lines: whole, at least 1 and small enough for a float to hold."""
    count = require_whole(value, name, least=1)
    if not is_number(value):
        raise ValueError(f"{name} is too large to measure with, got {shown(value)}")
    return count


def chunk_durations_ms(
    bars_per_chunk: Sequence[int], bpm: float, beats_per_bar: int = DEFAULT_BEATS_PER_BAR
) -> list[int]:
    """Whole-bar section lengths in milliseconds, for a music model that plans by sections."""
    counts = [
        require_count(bars, f"bars_per_chunk[{position}]")
        for position, bars in enumerate(require_list(bars_per_chunk, "bars_per_chunk"))
    ]
    if not counts:
        raise ValueError("bars_per_chunk must list at least one section")
    tempo = require_positive(bpm, "bpm")
    bar_ms = 60_000.0 * require_count(beats_per_bar, "beats_per_bar") / tempo
    lengths = [bars * bar_ms for bars in counts]
    for position, length in enumerate(lengths):
        if not math.isfinite(length):
            raise ValueError(
                f"bars_per_chunk[{position}] is too long to count in ms at {bpm!r} bpm"
            )
    return [round(length) for length in lengths]
