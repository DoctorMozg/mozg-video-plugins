"""The sound a take is made against: the field that takes it, and what the marker waits for."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TargetAudio:
    """The input field that takes the sound, the marker of the stretch of it that goes in, and
    the requests whose output the marker stands for; none for a file of the package.
    """

    field: str
    marker: str
    needs: tuple[str, ...] = ()
