"""What the dvr-render tests share about a timeline and its master: facts and a correct master."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.deliver import ColourTags, MediaFacts
from dvrkit.render_facts import MEASURED_OUTPUT_SPACE, TimelineFacts, check_master
from media_files import ClipSpec, make_clip

# What ffprobe reads on a ProRes 422 HQ master that Resolve rendered with Rec.709 Gamma 2.2 output.
MASTER_COLOUR = ColourTags("bt709", "bt470m", "bt709", "")


def timeline_facts(**changes: Any) -> TimelineFacts:  # noqa: ANN401
    """A 26 s vertical timeline at 30 fps with three clips, in the measured colour space."""
    facts = TimelineFacts(
        name="cut",
        width=1080,
        height=1920,
        rate=30.0,
        frames=780,
        video_items=3,
        output_space=MEASURED_OUTPUT_SPACE,
    )
    return replace(facts, **changes)


def good_master(timeline: TimelineFacts) -> MediaFacts:
    """What ffprobe reads on a correct master of this timeline."""
    samples = timeline.seconds * 48000
    return MediaFacts(
        width=timeline.width,
        height=timeline.height,
        fps=float(timeline.exact_rate),
        duration=float(timeline.seconds),
        video_codec="prores",
        audio_codec="pcm_s24le",
        sample_rate=48000,
        channels=2,
        video_profile="HQ",
        pix_fmt="yuv422p10le",
        frames=timeline.frames,
        audio_samples=round(samples),
        colour=MASTER_COLOUR,
    )


def master(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """The correct master of the standard timeline, with some facts changed."""
    return replace(good_master(timeline_facts()), **changes)


def codes_of(timeline: TimelineFacts, facts: MediaFacts) -> list[str]:
    return [finding.code for finding in check_master(timeline, facts)]


def tiny_timeline(**changes: Any) -> TimelineFacts:  # noqa: ANN401
    """The timeline that `make_master` makes a correct master of: one second at 64x36."""
    return timeline_facts(**{"width": 64, "height": 36, "frames": 30, **changes})


def make_master(folder: Path, name: str = "m.mov", **options: Any) -> Path:  # noqa: ANN401
    """A real ProRes file with PCM sound, as Resolve tags a Rec.709 Gamma 2.2 master."""
    spec = ClipSpec(
        name=name,
        frames=30,
        rate="30",
        size=(64, 36),
        video_codec="prores_ks",
        pix_fmt="yuv422p10le",
        # ffmpeg spells BT.470 M "gamma22"; ffprobe prints it back as bt470m.
        colour=("bt709", "gamma22", "bt709"),
        audio_codec="pcm_s24le",
        video_args=("-profile:v", "3"),
    )
    return make_clip(folder, replace(spec, **options))
