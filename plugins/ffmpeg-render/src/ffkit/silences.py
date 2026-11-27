"""Reads the silences that ffmpeg's `silencedetect` prints; kept free of numpy so light commands
can use it."""

from __future__ import annotations

import re

_SILENCE_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def parse_silences(text: str, duration: float) -> list[tuple[float, float]]:
    found: list[tuple[float, float]] = []
    open_at: float | None = None
    for line in text.splitlines():
        if (start := _SILENCE_START.search(line)) is not None:
            open_at = max(float(start.group(1)), 0.0)
        elif (end := _SILENCE_END.search(line)) is not None and open_at is not None:
            found.append((open_at, float(end.group(1))))
            open_at = None
    if open_at is not None:
        found.append((open_at, duration))
    return found
