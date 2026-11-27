"""What a file must hold for a slice or a part of it to be cut: a sound, and the end of the cut."""

from __future__ import annotations

from typing import Final

from falkit.fetch_probe import Inspection
from falkit.media_forms import seconds_text
from falkit.text import quoted

# A container lasts a few milliseconds more or less than it says; one frame of the usual sound
# codecs (1152 samples of an MP3 at 44.1 kHz) is 26 ms.
SLICE_SLACK_SECONDS: Final = 0.05


def slice_problem(name: str, found: Inspection, end: float, noun: str = "slice") -> str | None:
    """Why a probed file cannot give a cut (`noun`) that ends at `end` seconds; None when it can."""
    if not isinstance(found, Inspection):
        raise ValueError(f"found must be an Inspection, got {quoted(found)}")
    probe = found.probe
    if not probe.has_audio:
        return f"{name} holds no sound, so no {noun} can be cut from it"
    if not (found.sample_rate and found.channels):
        return f"{name} has a sound with no sample rate or no channels, so nothing can be decoded"
    if probe.duration_s is None:
        return f"{name} has no length that ffprobe can measure, so no {noun} can be placed in it"
    if end > probe.duration_s + SLICE_SLACK_SECONDS:
        lasts = f"{probe.duration_s:.2f}"
        return f"the {noun} ends at {seconds_text(end)} s and {name} lasts only {lasts} s"
    return None
