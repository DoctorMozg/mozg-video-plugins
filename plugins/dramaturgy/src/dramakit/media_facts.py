"""What a kept media file measures: length, picture size and rate, whether it has sound or an
alpha channel, and its integrated loudness. The programs are ffprobe and ffmpeg."""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Final

from dramakit.media_probe import PROBE_TIMEOUT_S, UnreadableMedia, run_probe

LOG = logging.getLogger(__name__)

# A file is measured for loudness by playing all of it, so it gets longer than a probe.
LOUDNESS_TIMEOUT_S: Final = 120.0
_SHOWN: Final = 80
# The pixel formats ffprobe names for a picture that carries transparency, by their leading letters.
_ALPHA_FORMATS: Final = ("rgba", "bgra", "argb", "abgr", "ya", "yuva", "gbrap")
_INTEGRATED: Final = re.compile(r"^\s*I:\s*(?P<lufs>-?[0-9.]+|-inf)\s*LUFS", re.MULTILINE)


@dataclass(frozen=True, kw_only=True)
class PictureFacts:
    width: int
    height: int
    fps: float
    alpha: bool


@dataclass(frozen=True, kw_only=True)
class MediaFacts:
    """The first picture stream and the first sound stream of a file, as ffprobe reads them."""

    # None for a still picture, which lasts no time.
    length_s: float | None
    picture: PictureFacts | None
    has_audio: bool


def media_facts(path: Path) -> MediaFacts:
    """Reads the file with ffprobe; a file it cannot read, or that has neither picture nor sound,
    is refused."""
    document = _probe(path)
    streams = document.get("streams")
    found = streams if isinstance(streams, list) else []
    picture = next((each for each in found if _kind(each) == "video"), None)
    has_audio = any(_kind(each) == "audio" for each in found)
    if picture is None and not has_audio:
        raise UnreadableMedia("has neither a picture nor a sound for ffprobe to read")
    return MediaFacts(
        length_s=_length(document),
        picture=None if picture is None else _picture(picture),
        has_audio=has_audio,
    )


def integrated_loudness(path: Path) -> float:
    """The integrated loudness of the file's sound in LUFS, by the EBU R128 meter of ffmpeg."""
    command = ["ffmpeg", "-nostdin", "-nostats", "-hide_banner", "-i", str(path), "-vn"]
    command += ["-af", "ebur128=framelog=quiet", "-f", "null", "-"]
    LOG.debug("measuring the loudness of %s", path)
    # The meter prints its running values first and its summary last.
    printed = list(_INTEGRATED.finditer(run_probe(command, LOUDNESS_TIMEOUT_S).stderr_text))
    if not printed:
        raise UnreadableMedia("gave ffmpeg no loudness to print; it may have no sound")
    value = float(printed[-1]["lufs"])
    if not math.isfinite(value) or value <= -70:
        raise UnreadableMedia("is silent; its loudness cannot be recorded")
    return value


def _probe(path: Path) -> dict[str, object]:
    shown = "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,pix_fmt:format=duration"
    command = ["ffprobe", "-v", "error", "-show_entries", shown, "-of", "json", "-i", str(path)]
    try:
        document = json.loads(run_probe(command, PROBE_TIMEOUT_S).stdout_text)
    except json.JSONDecodeError as error:
        raise UnreadableMedia("gave ffprobe nothing readable to print") from error
    if not isinstance(document, dict):
        raise UnreadableMedia("gave ffprobe nothing readable to print")
    return document


def _kind(stream: object) -> object:
    return stream.get("codec_type") if isinstance(stream, dict) else None


def _length(document: dict[str, object]) -> float | None:
    block = document.get("format")
    raw = block.get("duration") if isinstance(block, dict) else None
    # A still picture has no duration, and ffprobe prints none or N/A.
    if raw is None or raw == "N/A":
        return None
    try:
        length = float(str(raw))
    except ValueError as error:
        raise UnreadableMedia(f"has no length for ffprobe to print (it printed {raw!r})") from error
    if not math.isfinite(length) or length <= 0:
        raise UnreadableMedia(f"has no length above 0 for ffprobe to print (it printed {raw!r})")
    return length


def _picture(stream: object) -> PictureFacts:
    assert isinstance(stream, dict)
    width, height = stream.get("width"), stream.get("height")
    if not isinstance(width, int) or not isinstance(height, int) or width < 1 or height < 1:
        raise UnreadableMedia("has a picture with no size for ffprobe to print")
    pixel_format = str(stream.get("pix_fmt", ""))
    return PictureFacts(
        width=width,
        height=height,
        fps=_rate(stream.get("avg_frame_rate")) or _rate(stream.get("r_frame_rate")) or 0.0,
        alpha=pixel_format.startswith(_ALPHA_FORMATS),
    )


def _rate(raw: object) -> float | None:
    try:
        rate = float(Fraction(str(raw)))
    except (ValueError, ZeroDivisionError):
        return None
    return rate if rate > 0 else None
