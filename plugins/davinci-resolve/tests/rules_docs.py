"""Calls and file builders shared by the tests of the probe rules."""

from __future__ import annotations

from typing import Any

from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import Expectation, ProbeRules, QcFinding
from probe_docs import healthy_audio, healthy_media, healthy_video

RULES = ProbeRules()
# What a 5 s ambience shot of a 24 fps FHD project says about its file.
PLAN = Expectation(planned_s=5.0, fps=24.0, size=(1920, 1080), audio_content="ambience")

# The documented order of the rule list: the fails, then the warns.
ORDER = [
    "no_video",
    "no_frames",
    "frames_off_plan",
    "audio_missing",
    "frame_rate_drift",
    "frame_rate_not_timeline",
    "size_nonstandard",
    "size_odd",
    "aspect_differs",
    "colour_untagged",
    "colour_hdr",
    "aac_audio",
    "audio_rate",
    "audio_length",
    "interlaced",
    "rotated",
    "non_square_pixels",
    "frame_count_claim",
    "several_video_streams",
    "hold_not_shot",
]
FAIL_CODES = ORDER[:4]


def gate(media: MediaFacts, expectation: Expectation | None = None) -> tuple[QcFinding, ...]:
    return RULES.findings_for(media, expectation)


def codes(media: MediaFacts, expectation: Expectation | None = None) -> list[str]:
    return [finding.code for finding in gate(media, expectation)]


def message_of(media: MediaFacts, code: str, expectation: Expectation | None = None) -> str:
    """The message of the one finding with this code; the call fails when there is not one."""
    found = [finding.message for finding in gate(media, expectation) if finding.code == code]
    assert len(found) == 1, f"{code}: expected one finding, got {found}"
    return found[0]


def clip(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """The healthy file with these changes made to its picture."""
    return healthy_media(video=healthy_video(**changes))


def sound(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """The healthy file with these changes made to its sound."""
    return healthy_media(audio=healthy_audio(**changes))


def picture_file(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A picture file: one frame, no sound and the kind the prober gives such a file."""
    video = healthy_video(**{"frames": 1, "frames_claimed": 1, "duration_s": None, **changes})
    return healthy_media(kind="image", video=video, audio=None, audio_streams=0, duration_s=None)


def audio_file() -> MediaFacts:
    return healthy_media(kind="audio", video=None, video_streams=0)


def empty_file() -> MediaFacts:
    return healthy_media(kind="none", video=None, audio=None, video_streams=0, audio_streams=0)


def wreck() -> MediaFacts:
    """A clip that earns every rule a file with a picture and a sound can earn, but one."""
    video = healthy_video(
        frames=0,
        frames_claimed=121,
        duration_s=0.0,
        width=1001,
        height=481,
        sample_aspect_ratio=Rate(4, 3),
        avg_frame_rate=Rate(1152, 49),
        colour_primaries="bt2020",
        colour_transfer=None,
        colour_space=None,
        field_order="tt",
        rotation=90,
    )
    audio = healthy_audio(codec="aac", sample_rate=32000, duration_s=5.3)
    return healthy_media(video=video, audio=audio, video_streams=2)


# The shot that goes with `wreck`: audio_content stays none, so its sound is not missing.
WRECK_PLAN = Expectation(planned_s=5.0, fps=30.0, size=(1920, 1080))
