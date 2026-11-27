"""The checks a delivered file is held to: shape, length, colour tags and loudness."""

from __future__ import annotations

from collections.abc import Sequence

from dvrkit.deliver import FPS_TOLERANCE, DeliverySpec, Loudness, MediaFacts

# What ffprobe calls the streams that libx264 and the native aac encoder write.
DELIVERED_CODECS = ("h264", "aac")


def rates_differ(left: float, right: float) -> bool:
    """True when two frame rates are further apart than FPS_TOLERANCE."""
    return abs(left - right) > FPS_TOLERANCE


def _tag_text(tags: Sequence[str]) -> str:
    return "/".join(tag or "unset" for tag in tags)


def colour_problems(spec: DeliverySpec, delivered: MediaFacts, master: MediaFacts) -> list[str]:
    """The file must carry the promised tags and, unless retagging is asked for, must not rename
    a picture its master describes."""
    problems: list[str] = []
    if delivered.colour != spec.colour:
        problems.append(
            f"colour tags are {_tag_text(delivered.colour)}, not {_tag_text(spec.colour)}"
        )
    if spec.retag_colour:
        return problems
    # A master container may carry no range, so only matrix, transfer and primaries are compared.
    said = master.colour[:3]
    promised = spec.colour[:3]
    if any(said) and said != promised:
        problems.append(
            f"the master says {_tag_text(said)} but the file says {_tag_text(promised)}: "
            "its picture is renamed"
        )
    return problems


def _format_problems(spec: DeliverySpec, delivered: MediaFacts) -> list[str]:
    problems: list[str] = []
    if (delivered.width, delivered.height) != (spec.width, spec.height):
        problems.append(
            f"size is {delivered.width}x{delivered.height}, not {spec.width}x{spec.height}"
        )
    if rates_differ(delivered.fps, spec.fps):
        problems.append(f"frame rate is {delivered.fps:.2f}, not {spec.fps:g}")
    if (delivered.video_codec, delivered.audio_codec) != DELIVERED_CODECS:
        wanted = "/".join(DELIVERED_CODECS)
        problems.append(f"codecs are {delivered.video_codec}/{delivered.audio_codec}, not {wanted}")
    if (delivered.sample_rate, delivered.channels) != (spec.sample_rate, spec.channels):
        problems.append(
            f"audio is {delivered.sample_rate} Hz with {delivered.channels} channels, "
            f"not {spec.sample_rate} Hz with {spec.channels}"
        )
    return problems


def _length_problems(spec: DeliverySpec, delivered: MediaFacts, master: MediaFacts) -> list[str]:
    problems: list[str] = []
    if master.frames and delivered.frames and delivered.frames != master.frames:
        problems.append(f"frame count is {delivered.frames}, the master has {master.frames}")
    if abs(delivered.duration - master.duration) > spec.duration_tolerance:
        problems.append(
            f"length is {delivered.duration:.2f} s, the master is {master.duration:.2f} s"
        )
    return problems


def _loudness_problems(spec: DeliverySpec, loudness: Loudness) -> list[str]:
    problems: list[str] = []
    if abs(loudness.integrated - spec.target_lufs) > spec.lufs_tolerance:
        wanted = f"{spec.target_lufs:g} ± {spec.lufs_tolerance:g}"
        problems.append(f"integrated loudness is {loudness.integrated:.1f} LUFS, target {wanted}")
    if loudness.true_peak > spec.max_true_peak:
        problems.append(f"true peak is {loudness.true_peak:.1f} dBTP, limit {spec.max_true_peak:g}")
    return problems


def check(
    spec: DeliverySpec, delivered: MediaFacts, loudness: Loudness, master: MediaFacts
) -> list[str]:
    """Everything wrong with a delivered file against the spec and its master; empty when clean."""
    return [
        *_format_problems(spec, delivered),
        *_length_problems(spec, delivered, master),
        *colour_problems(spec, delivered, master),
        *_loudness_problems(spec, loudness),
    ]
