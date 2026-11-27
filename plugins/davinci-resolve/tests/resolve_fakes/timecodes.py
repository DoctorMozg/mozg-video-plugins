"""Frame and timecode arithmetic for the fakes, apart from dvrkit so a bug there cannot hide."""

from __future__ import annotations


def nominal_fps(rate: float) -> int:
    """The whole-number rate timecode counts in: 23.976 counts in 24, as Resolve's timelines do."""
    return round(rate)


def to_frames(timecode: str, fps: int) -> int:
    hours, minutes, seconds, frames = (int(part) for part in timecode.split(":"))
    return ((hours * 60 + minutes) * 60 + seconds) * fps + frames


def to_timecode(frames: int, fps: int) -> str:
    seconds, ff = divmod(frames, fps)
    minutes, ss = divmod(seconds, 60)
    hours, mm = divmod(minutes, 60)
    return f"{hours:02d}:{mm:02d}:{ss:02d}:{ff:02d}"
