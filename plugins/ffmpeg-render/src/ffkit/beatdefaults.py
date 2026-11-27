"""Beat-command defaults the argument parser reads; kept free of numpy so `--help` stays light."""

from __future__ import annotations

from dataclasses import dataclass

TRACKERS = ("auto", "beat-this", "numpy")


@dataclass(frozen=True)
class FitOptions:
    within_frames: int = 8
    near_start_s: float = 0.4
    cut_lead_frames: int = 2
    min_shot_frames: int = 6
    # How far a slide or ramp may move a peak: a beat farther off is a different moment.
    land_frames: int = 12
    pace: bool = True
