"""What ffprobe says of a media file: the facts the plan and the checks of the output need."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Protocol

from ffkit.errors import ProbeError
from ffkit.mediarun import ToolError, run_tool

LOG = logging.getLogger(__name__)

PROBE_TIMEOUT_S = 60.0
IMAGE_FORMATS = ("image2", "_pipe", "png", "jpeg", "webp")
# The transfer curves (HLG and PQ) of high dynamic range video, as ffprobe names them.
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")


@dataclass(frozen=True)
class MediaFacts:
    """The first video and first audio stream of a file; a field the file leaves out is None."""

    path: Path
    duration_s: float | None
    is_image: bool
    video_codec: str | None = None
    width: int | None = None
    height: int | None = None
    fps: Fraction | None = None
    pix_fmt: str | None = None
    color_space: str | None = None
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_range: str | None = None
    video_frames: int | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    container: str | None = None
    bit_rate: int | None = None

    @property
    def has_video(self) -> bool:
        return self.video_codec is not None

    @property
    def has_audio(self) -> bool:
        return self.audio_codec is not None

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in HDR_TRANSFERS


class Prober(Protocol):
    def probe(self, path: Path) -> MediaFacts:
        """The facts of the file; raises `ProbeError` when it cannot be read."""


def _rate(text: object) -> Fraction | None:
    if not isinstance(text, str) or "/" not in text:
        return None
    num, _, den = text.partition("/")
    try:
        value = Fraction(int(num), int(den))
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def _int(value: object) -> int | None:
    try:
        return int(str(value))
    except ValueError:
        return None


def _float(value: object) -> float | None:
    try:
        return float(str(value))
    except ValueError:
        return None


def _known(value: object) -> str | None:
    return value if isinstance(value, str) and value != "unknown" else None


def facts_from_json(path: Path, document: dict[str, object]) -> MediaFacts:
    """The facts in an ffprobe `-show_format -show_streams` document."""
    listed = document.get("streams")
    streams = [s for s in listed if isinstance(s, dict)] if isinstance(listed, list) else []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    container = document.get("format")
    container = container if isinstance(container, dict) else {}
    name = str(container.get("format_name", ""))
    duration = _float(container.get("duration")) if "duration" in container else None
    facts = MediaFacts(
        path=path,
        duration_s=duration,
        is_image=video is not None and any(each in name for each in IMAGE_FORMATS),
        container=name.split(",")[0] or None,
        bit_rate=_int(container.get("bit_rate")),
    )
    fields: dict[str, object] = {}
    if video is not None:
        fields |= {
            "video_codec": str(video.get("codec_name")),
            "width": _int(video.get("width")),
            "height": _int(video.get("height")),
            "fps": _rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate")),
            "pix_fmt": _known(video.get("pix_fmt")),
            "color_space": _known(video.get("color_space")),
            "color_primaries": _known(video.get("color_primaries")),
            "color_transfer": _known(video.get("color_transfer")),
            "color_range": _known(video.get("color_range")),
            "video_frames": _int(video.get("nb_frames")),
        }
    if audio is not None:
        fields |= {
            "audio_codec": str(audio.get("codec_name")),
            "sample_rate": _int(audio.get("sample_rate")),
            "channels": _int(audio.get("channels")),
        }
    return MediaFacts(**{**facts.__dict__, **fields})


class FfprobeProber:
    """Probes with the ffprobe on the PATH; no shell is involved."""

    def probe(self, path: Path) -> MediaFacts:
        if not path.is_file():
            raise ProbeError(f"the file is not there: {path}")
        command = [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
        ]
        command += ["-i", str(path)]
        LOG.debug("probing %s", path)
        try:
            done = run_tool(command, PROBE_TIMEOUT_S)
        except ToolError as error:
            raise ProbeError(f"ffprobe cannot read {path}: {error}") from error
        try:
            document = json.loads(done.stdout_text)
        except ValueError as error:
            raise ProbeError(f"ffprobe gave no JSON for {path}: {error}") from error
        return facts_from_json(path, document)
