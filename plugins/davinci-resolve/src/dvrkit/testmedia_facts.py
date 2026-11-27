"""What ffprobe says about a clip this tool made, and whether it keeps the claims of its kind.

The reader is deliberately separate from dvr-probe: a test clip must be checked by something that
is not the tool the clip is made to exercise.
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from pathlib import Path
from typing import TypeVar

from dvrkit.commands import BytesRunner
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict
from dvrkit.testmedia_kinds import (
    AUDIO_OFFSET_TOLERANCE_S,
    ClipError,
    Expected,
    ExpectedAudio,
    require_instance,
)
from dvrkit.testmedia_tools import run_media_tool
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)
_T = TypeVar("_T")

PROBE_TIMEOUT_S = 60.0
# ffprobe leaves an untagged colour field out, and some builds print these words instead.
_UNTAGGED = ("", "unknown", "unspecified", "N/A")
_SQUARE_PIXELS = ("1:1", "0:1", "N/A")
_COLOUR_KEYS = ("color_range", "color_space", "color_transfer", "color_primaries")


@dataclass(frozen=True)
class AudioFacts:
    codec: str
    rate: int
    channels: int
    seconds: float


@dataclass(frozen=True)
class ClipFacts:
    """The first picture and the first sound of a clip, with every frame decoded and counted."""

    video_codec: str
    profile: str
    pix_fmt: str
    width: int
    height: int
    # The container's count against the decoder's: a cut-off file claims more than it holds.
    frames: int
    decoded_frames: int
    r_frame_rate: str
    avg_frame_rate: str
    # (range, space, transfer, primaries) as ffprobe spells them; None when none is tagged.
    colour: tuple[str, str, str, str] | None
    sample_aspect_ratio: str
    seconds: float
    audio: AudioFacts | None
    tags: tuple[tuple[str, str], ...]

    @property
    def fps(self) -> float:
        return _as_float(self.r_frame_rate)

    @property
    def avg_fps(self) -> float:
        return _as_float(self.avg_frame_rate)


def _as_float(rate: str) -> float:
    try:
        return float(Fraction(rate))
    except (ValueError, ZeroDivisionError):
        # ffprobe writes 0/0 for a rate it could not work out.
        return 0.0


def _whole(value: object) -> int:
    if isinstance(value, int | str) and not isinstance(value, bool):
        with suppress(ValueError):
            number = int(value)
            if number >= 0:
                return number
    raise ValueError("expected a non-negative whole number")


def _seconds(value: object) -> float:
    if isinstance(value, int | float | str) and not isinstance(value, bool):
        with suppress(ValueError):
            seconds = float(value)
            if isfinite(seconds) and seconds >= 0:
                return seconds
    raise ValueError("expected a length in seconds")


def _text(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value
    raise ValueError("expected a name")


def _optional_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _field(stream: dict[str, object], key: str, convert: Callable[[object], _T], clip: str) -> _T:
    value = stream.get(key)
    try:
        return convert(value)
    except ValueError as error:
        raise ClipError(f"ffprobe gave {key} {clipped(repr(value))} for {clip}: {error}") from error


def _streams(document: object, clip: str) -> list[dict[str, object]]:
    streams = document.get("streams") if isinstance(document, dict) else None
    if not isinstance(streams, list):
        raise ClipError(f"ffprobe printed no list of streams for {clip}")
    return [stream for stream in streams if isinstance(stream, dict)]


def _first(streams: list[dict[str, object]], kind: str) -> dict[str, object] | None:
    return next((stream for stream in streams if stream.get("codec_type") == kind), None)


def _colour(video: dict[str, object]) -> tuple[str, str, str, str] | None:
    found = tuple(_optional_text(video.get(key)) for key in _COLOUR_KEYS)
    if all(value in _UNTAGGED for value in found):
        return None
    return found[0], found[1], found[2], found[3]


def _audio_facts(stream: dict[str, object], clip: str) -> AudioFacts:
    return AudioFacts(
        codec=_field(stream, "codec_name", _text, clip),
        rate=_field(stream, "sample_rate", _whole, clip),
        channels=_field(stream, "channels", _whole, clip),
        seconds=_field(stream, "duration", _seconds, clip),
    )


def _container_tags(document: object) -> tuple[tuple[str, str], ...]:
    container = document.get("format") if isinstance(document, dict) else None
    tags = container.get("tags") if isinstance(container, dict) else None
    if not isinstance(tags, dict):
        return ()
    return tuple(
        (key, value)
        for key, value in tags.items()
        if isinstance(value, str) and isinstance(key, str)
    )


def parse_facts(output: str, clip: str) -> ClipFacts:
    """Reads ffprobe's JSON for `clip`; a missing picture or a nonsense number is a ClipError."""
    if not isinstance(output, str):
        raise ValueError(f"output must be a str, got {type(output).__name__}")
    require_text(clip, "clip")
    try:
        document = loads_strict(output)
    except ValueError as error:
        raise ClipError(
            f"ffprobe printed no usable JSON for {clip}: {clipped(str(error))}"
        ) from error
    streams = _streams(document, clip)
    video = _first(streams, "video")
    if video is None:
        raise ClipError(f"ffprobe found no picture in {clip}")
    audio = _first(streams, "audio")
    return ClipFacts(
        video_codec=_field(video, "codec_name", _text, clip),
        profile=_optional_text(video.get("profile")),
        pix_fmt=_field(video, "pix_fmt", _text, clip),
        width=_field(video, "width", _whole, clip),
        height=_field(video, "height", _whole, clip),
        frames=_field(video, "nb_frames", _whole, clip),
        decoded_frames=_field(video, "nb_read_frames", _whole, clip),
        r_frame_rate=_field(video, "r_frame_rate", _text, clip),
        avg_frame_rate=_field(video, "avg_frame_rate", _text, clip),
        colour=_colour(video),
        sample_aspect_ratio=_optional_text(video.get("sample_aspect_ratio")) or "N/A",
        seconds=_field(video, "duration", _seconds, clip),
        audio=None if audio is None else _audio_facts(audio, clip),
        tags=_container_tags(document),
    )


def read_facts(
    path: Path, run: BytesRunner = subprocess.run, timeout: float = PROBE_TIMEOUT_S
) -> ClipFacts:
    """Asks ffprobe about the clip, decoding every frame; a clip that will not open fails."""
    require_instance(path, Path, "path")
    # An absolute path cannot be mistaken for an option.
    argv = ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format"]
    argv += ["-of", "json", str(path.absolute())]
    captured = run_media_tool(argv, timeout, run, f"read {path.name}")
    return parse_facts(captured.stdout.decode("utf-8", errors="replace"), path.name)


def _differences(*pairs: tuple[str, object, object]) -> list[str]:
    return [
        f"{label} is {actual!r}, expected {wanted!r}"
        for label, actual, wanted in pairs
        if actual != wanted
    ]


def _frame_rate_problems(facts: ClipFacts, expected: Expected) -> list[str]:
    problems = _differences(("r_frame_rate", facts.r_frame_rate, expected.r_frame_rate))
    if expected.avg_frame_rate is not None:
        return problems + _differences(
            ("avg_frame_rate", facts.avg_frame_rate, expected.avg_frame_rate)
        )
    if expected.avg_fps_range is None:
        return problems
    low, high = expected.avg_fps_range
    if not low <= facts.avg_fps <= high:
        problems.append(
            f"avg_frame_rate is {facts.avg_frame_rate!r} ({facts.avg_fps:.4f} fps), "
            f"expected {low:g} to {high:g} fps"
        )
    return problems


def _audio_problems(facts: ClipFacts, expected: ExpectedAudio | None) -> list[str]:
    if expected is None:
        return [] if facts.audio is None else ["there is a sound stream, expected none"]
    if facts.audio is None:
        return ["there is no sound stream, expected one"]
    problems = _differences(
        ("audio codec", facts.audio.codec, expected.codec),
        ("audio rate", facts.audio.rate, expected.rate),
        ("audio channels", facts.audio.channels, expected.channels),
    )
    offset = facts.audio.seconds - facts.seconds
    if abs(offset - expected.offset_s) > AUDIO_OFFSET_TOLERANCE_S:
        problems.append(
            f"the sound runs {offset:+.3f} s against the picture, "
            f"expected {expected.offset_s:+.3f} s within {AUDIO_OFFSET_TOLERANCE_S:g} s"
        )
    return problems


def _decode_problems(facts: ClipFacts, expected: Expected) -> list[str]:
    if expected.decodes_fully:
        return _differences(("decoded frames", facts.decoded_frames, expected.frames))
    if facts.decoded_frames >= expected.frames:
        return [f"all {expected.frames} frames decode, expected a cut-off file"]
    return []


def claim_problems(facts: ClipFacts, expected: Expected) -> list[str]:
    """Every way the file differs from the claims of its kind; empty when it is as promised."""
    require_instance(facts, ClipFacts, "facts")
    require_instance(expected, Expected, "expected")
    problems = _differences(
        ("video codec", facts.video_codec, expected.video_codec),
        ("profile", facts.profile, expected.profile),
        ("pixel format", facts.pix_fmt, expected.pix_fmt),
        ("width", facts.width, expected.width),
        ("height", facts.height, expected.height),
        ("frames in the container", facts.frames, expected.frames),
        ("colour tags", facts.colour, expected.colour),
    )
    problems += _frame_rate_problems(facts, expected)
    problems += _audio_problems(facts, expected.audio)
    problems += _decode_problems(facts, expected)
    problems += [
        f"the container tag {key} is missing or has another value"
        for key, value in expected.tags
        if (key, value) not in facts.tags
    ]
    # Generators and cameras both write square pixels; a filter that rounds a size can break that.
    if facts.sample_aspect_ratio not in _SQUARE_PIXELS:
        problems.append(
            f"the pixels are not square: sample aspect ratio {facts.sample_aspect_ratio}"
        )
    return problems
