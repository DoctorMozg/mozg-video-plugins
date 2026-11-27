"""Reads what ffprobe and the ebur128 meter print about a file into the values of a delivery."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any, TypeVar

from dvrkit.deliver import ColourTags, DeliveryError, Loudness, MediaFacts
from dvrkit.report import clipped
from dvrkit.strict_json import NonFiniteNumberError, RepeatedKeyError, loads_strict

_T = TypeVar("_T")

_COUNT = re.compile(r"[0-9]+")
_INTEGRATED = re.compile(r"^\s*I:\s+(-inf|-?[0-9]+(?:\.[0-9]+)?)\s+LUFS", re.MULTILINE)
# With peak=sample+true a sample peak comes first and must not pass for the true peak.
_TRUE_PEAK = re.compile(r"True peak:\s+Peak:\s+(-inf|-?[0-9]+(?:\.[0-9]+)?)\s+dBFS")
PROBE_FIELDS = (
    "stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,nb_frames,"
    "sample_rate,channels,duration_ts,time_base,"
    "color_space,color_transfer,color_primaries,color_range"
    ":format=duration"
)


def _stream(data: dict[str, Any], kind: str, path: Path) -> dict[str, Any]:
    for stream in data.get("streams") or []:
        if stream.get("codec_type") == kind:
            found: dict[str, Any] = stream
            return found
    raise DeliveryError(f"{path.name} has no {kind} stream")


def _count(value: object) -> int:
    """A count ffprobe may print as N/A."""
    text = str(value)
    return int(text) if _COUNT.fullmatch(text) else 0


def _samples(audio: dict[str, Any], sample_rate: int) -> int:
    """The length in samples, known only when the stream counts in them."""
    try:
        counts_samples = Fraction(str(audio.get("time_base"))) == Fraction(1, sample_rate)
    except (ValueError, ZeroDivisionError):
        return 0
    return _count(audio.get("duration_ts")) if counts_samples else 0


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"not a name: {value!r}")
    return value


def _rate(value: object) -> float:
    return float(Fraction(str(value)))


def _seconds(value: object) -> float:
    length = float(str(value))
    if not math.isfinite(length) or length < 0:
        raise ValueError(f"not a length: {value!r}")
    return length


def _read(path: Path, what: str, convert: Callable[[Any], _T], value: object) -> _T:
    try:
        return convert(value)
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise DeliveryError(f"ffprobe gave no usable {what} for {path.name} ({value!r})") from error


def parse_probe(output: bytes, path: Path) -> MediaFacts:
    """Reads the first picture and the first sound out of ffprobe's JSON for one file."""
    try:
        data = loads_strict(output.decode("utf-8", errors="replace"))
    except (RepeatedKeyError, NonFiniteNumberError) as error:
        reason = clipped(str(error))
        raise DeliveryError(
            f"ffprobe printed JSON that is refused for {path.name}: {reason}"
        ) from error
    except ValueError as error:
        raise DeliveryError(f"ffprobe did not print JSON for {path.name}") from error
    if not isinstance(data, dict):
        raise DeliveryError(f"ffprobe did not print an object for {path.name}")
    video, audio = _stream(data, "video", path), _stream(data, "audio", path)
    sample_rate = _read(path, "sample rate", int, audio.get("sample_rate"))
    return MediaFacts(
        width=_read(path, "picture width", int, video.get("width")),
        height=_read(path, "picture height", int, video.get("height")),
        fps=_read(path, "frame rate", _rate, video.get("r_frame_rate")),
        duration=_read(path, "duration", _seconds, (data.get("format") or {}).get("duration")),
        video_codec=_read(path, "picture codec", _text, video.get("codec_name")),
        audio_codec=_read(path, "sound codec", _text, audio.get("codec_name")),
        sample_rate=sample_rate,
        channels=_read(path, "channel count", int, audio.get("channels")),
        video_profile=str(video.get("profile", "")),
        pix_fmt=str(video.get("pix_fmt", "")),
        frames=_count(video.get("nb_frames")),
        audio_samples=_samples(audio, sample_rate),
        colour=ColourTags(
            matrix=str(video.get("color_space", "")),
            transfer=str(video.get("color_transfer", "")),
            primaries=str(video.get("color_primaries", "")),
            range=str(video.get("color_range", "")),
        ),
    )


def parse_ebur128(log_text: str) -> Loudness:
    """Reads the integrated loudness and the true peak from ffmpeg's ebur128 summary."""
    # The filter also logs a running "I:" per block, so only the closing summary counts.
    _, marker, summary = log_text.rpartition("Summary:")
    if not marker:
        raise DeliveryError("ebur128 printed no summary; the audio stream may be empty")
    integrated, peak = _INTEGRATED.search(summary), _TRUE_PEAK.search(summary)
    if integrated is None or peak is None:
        raise DeliveryError("could not read the loudness and true peak from the ebur128 summary")
    return Loudness(integrated=float(integrated.group(1)), true_peak=float(peak.group(1)))
