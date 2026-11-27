"""The settings of the cut checks and their error; no numpy, so the command line imports them
cheaply."""

from __future__ import annotations

from dataclasses import dataclass

from ffkit.cutkind import SENTENCE_GAP_S
from ffkit.errors import FfkitError

SCHEMA = "ffkit-cuts/1"


class CutError(FfkitError):
    """A cut check or snap that cannot run; the message names the shot or the file."""


@dataclass(frozen=True)
class TailSettings:
    """Every number is a heuristic from one phone clip with a close microphone. On 11 synthetic
    voice lines (2026-11-19) the check flagged 11 of 11 cuts into speech in a clean mix and 6 to 10
    of 11 with room noise or a bed, and no cut made in a gap; recordings of a person in a room are
    UNTESTED. Levels are relative to the room floor, the percentile of the 10 ms levels."""

    highpass_hz: float = 100.0
    floor_percentile: float = 10.0
    voice_db: float = 15.0
    decayed_db: float = 6.0
    keep_ms: float = 120.0
    # Inclusive: levels come in 10 ms steps and a cut sits within a frame of where it was placed.
    lost_ms: float = 60.0
    onset_ms: float = 40.0
    sentence_gap_s: float = SENTENCE_GAP_S
    hold_phrase_ms: float = 180.0
    hold_jump_ms: float = 60.0
    guard_ms: float = 60.0
    onset_lead_ms: float = 80.0

    def __post_init__(self) -> None:
        if not 0 <= self.floor_percentile <= 100:
            raise CutError(f"floor percentile must lie in 0..100, got {self.floor_percentile:g}")
        if self.decayed_db >= self.voice_db:
            raise CutError(
                f"decayed line (+{self.decayed_db:g} dB) must lie under the voice line "
                f"(+{self.voice_db:g} dB)"
            )
        for name in ("keep_ms", "lost_ms", "onset_ms", "hold_phrase_ms", "hold_jump_ms"):
            if getattr(self, name) < 0:
                raise CutError(f"{name} must not be negative, got {getattr(self, name):g}")
