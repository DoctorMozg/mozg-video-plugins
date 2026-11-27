"""ffprobe documents, fake runners, fact builders and tiny real files for the probe tests."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.probe import AudioFacts, MediaFacts, MediaProber, Rate, VideoFacts

REMUX_TIMEOUT_S = 60


def _without_none(fields: Mapping[str, object]) -> dict[str, object]:
    return {key: value for key, value in fields.items() if value is not None}


def video_stream(**fields: object) -> dict[str, object]:
    """A 5 s H.264 stream as ffprobe prints it; a field given as None is left out."""
    stream: dict[str, object] = {
        "index": 0,
        "codec_name": "h264",
        "profile": "High",
        "codec_type": "video",
        "width": 1280,
        "height": 720,
        "sample_aspect_ratio": "1:1",
        "pix_fmt": "yuv420p",
        "level": 31,
        "field_order": "progressive",
        "r_frame_rate": "24/1",
        "avg_frame_rate": "24/1",
        "duration": "5.041667",
        "bit_rate": "4000000",
        "bits_per_raw_sample": "8",
        "nb_frames": "121",
        "nb_read_packets": "121",
        "start_time": "0.000000",
        "disposition": {"default": 1, "attached_pic": 0},
    }
    return _without_none({**stream, **fields})


def audio_stream(**fields: object) -> dict[str, object]:
    """A 5 s AAC stream at 48 kHz as ffprobe prints it; a field given as None is left out."""
    stream: dict[str, object] = {
        "index": 1,
        "codec_name": "aac",
        "profile": "LC",
        "codec_type": "audio",
        "sample_rate": "48000",
        "channels": 2,
        "channel_layout": "stereo",
        "duration": "5.056000",
        "bit_rate": "128000",
        "start_time": "0.000000",
    }
    return _without_none({**stream, **fields})


def probe_document(*streams: Mapping[str, object], **container: object) -> dict[str, object]:
    """What `ffprobe -show_format -show_streams -of json` prints for these streams."""
    base: dict[str, object] = {
        "filename": "clip.mp4",
        "nb_streams": len(streams),
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
        "duration": "5.056000",
        "size": "2500000",
        "tags": {"encoder": "Lavf60.16.100"},
    }
    return {
        "streams": [dict(stream) for stream in streams],
        "format": _without_none({**base, **container}),
    }


def completed(
    stdout: str = "", returncode: int = 0, stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["ffprobe"], returncode, stdout, stderr)


def printed(document: object) -> subprocess.CompletedProcess[str]:
    """A successful ffprobe run that printed this document."""
    return completed(json.dumps(document))


Reply = subprocess.CompletedProcess[str] | BaseException


class FakeFfprobe:
    """A runner that answers from a script and remembers what it was asked."""

    def __init__(self, reply: Reply | Callable[[Sequence[str]], Reply]) -> None:
        self._reply = reply
        self.calls: list[tuple[tuple[str, ...], float]] = []

    @property
    def names(self) -> list[str]:
        return [Path(argv[-1]).name for argv, _ in self.calls]

    def __call__(self, argv: Sequence[str], timeout_s: float) -> subprocess.CompletedProcess[str]:
        self.calls.append((tuple(argv), timeout_s))
        reply = self._reply(argv) if callable(self._reply) else self._reply
        if isinstance(reply, BaseException):
            raise reply
        return reply


def probe_streams(path: Path, *streams: Mapping[str, object], **container: object) -> MediaFacts:
    """Probes `path` with a fake ffprobe that prints a document of these streams."""
    runner = FakeFfprobe(printed(probe_document(*streams, **container)))
    return MediaProber(runner=runner).probe(path)


def picture_of(path: Path, **stream: object) -> VideoFacts:
    """The picture facts of `path` when ffprobe prints one typical video stream with changes."""
    facts = probe_streams(path, video_stream(**stream))
    assert facts.video is not None
    return facts.video


def sound_of(path: Path, **stream: object) -> AudioFacts:
    """The sound facts of `path` when ffprobe prints one typical audio stream with changes."""
    facts = probe_streams(path, audio_stream(**stream))
    assert facts.audio is not None
    return facts.audio


HEALTHY_VIDEO = VideoFacts(
    codec="h264",
    width=1920,
    height=1080,
    sample_aspect_ratio=Rate(1, 1),
    pix_fmt="yuv420p",
    bit_depth=8,
    r_frame_rate=Rate(24, 1),
    avg_frame_rate=Rate(24, 1),
    frames=121,
    frames_counted=True,
    frames_claimed=121,
    duration_s=5.041667,
    colour_range="tv",
    colour_primaries="bt709",
    colour_transfer="bt709",
    colour_space="bt709",
    field_order="progressive",
)
HEALTHY_AUDIO = AudioFacts(codec="pcm_s24le", sample_rate=48000, channels=2, duration_s=5.041667)
HEALTHY_MEDIA = MediaFacts(
    path=Path("clip.mov"),
    kind="video",
    container="mov,mp4,m4a,3gp,3g2,mj2",
    duration_s=5.056,
    size_bytes=1000,
    video=HEALTHY_VIDEO,
    audio=HEALTHY_AUDIO,
    video_streams=1,
    audio_streams=1,
)


def healthy_video(**changes: Any) -> VideoFacts:  # noqa: ANN401
    """A clean 5 s FHD clip of 24N+1 frames that no rule has anything to say about."""
    return replace(HEALTHY_VIDEO, **changes)


def healthy_audio(**changes: Any) -> AudioFacts:  # noqa: ANN401
    """Clean PCM at 48 kHz, as long as the picture of `healthy_video`."""
    return replace(HEALTHY_AUDIO, **changes)


def healthy_media(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A file with that picture and that sound; pass audio=None and audio_streams=0 to drop it."""
    return replace(HEALTHY_MEDIA, **changes)


def remux_with_rotation(source: Path, name: str, degrees: int) -> Path:
    """Copies a clip with a display matrix; `degrees` counts counter-clockwise, as ffmpeg does."""
    target = source.with_name(name)
    command = ["ffmpeg", "-nostdin", "-v", "error", "-n", "-display_rotation", str(degrees)]
    command += ["-i", str(source), "-c", "copy", str(target)]
    done = subprocess.run(
        command, capture_output=True, text=True, timeout=REMUX_TIMEOUT_S, check=False
    )
    if done.returncode != 0 or not target.exists():
        raise RuntimeError(f"ffmpeg could not rotate {source.name}: {done.stderr.strip()}")
    return target


def truncated_copy(source: Path, name: str, keep: float) -> Path:
    """The first `keep` share of a file's bytes, the way an interrupted download leaves it."""
    data = source.read_bytes()
    target = source.with_name(name)
    target.write_bytes(data[: int(len(data) * keep)])
    return target
