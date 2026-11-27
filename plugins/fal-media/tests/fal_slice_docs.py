"""Tiny real sound for the slice tests: a song whose seconds can be told apart, tagged copies."""

from __future__ import annotations

import atexit
import json
import shutil
import struct
import subprocess
import tempfile
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from falkit.fetch_process import ProcessResult, SubprocessRunner

RATE = 48_000
SONG_SECONDS = 8.0
# The song is silent but for a tone from its 2nd second to its 4th, so a slice shows where it began.
TONE_FROM = 2.0
TONE_TO = 4.0
# One frame of an MP3 at 48 kHz, the coarsest sound the tests cut.
ONE_FRAME_SECONDS = 1152 / RATE
LOUD = 1000
SECRET = "Secret Title 4711"
PLACE = "+37.3349-122.0090/"
_SONG_GRAPH = (
    "anullsrc=r=48000:cl=stereo,atrim=0:2[before];"
    "sine=frequency=440:sample_rate=48000:duration=2,aformat=channel_layouts=stereo[tone];"
    "anullsrc=r=48000:cl=stereo,atrim=0:4[after];"
    "[before][tone][after]concat=n=3:v=0:a=1[out]"
)
_TAGS = (
    *("-metadata", f"title={SECRET}", "-metadata", "artist=Secret Artist"),
    *("-metadata", f"location={PLACE}"),
)


@dataclass(frozen=True)
class Songs:
    """Made once for the whole run by the real ffmpeg; tests only read them."""

    wav: Path
    mp3: Path
    mono: Path
    tagged_wav: Path
    tagged_mp3: Path
    video: Path


def _ffmpeg(*args: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *args]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)


@lru_cache(maxsize=1)
def songs() -> Songs:
    root = Path(tempfile.mkdtemp(prefix="fal-slice-media-"))
    atexit.register(shutil.rmtree, root, True)
    wav, mp3, mono = root / "song.wav", root / "song.mp3", root / "mono.wav"
    _ffmpeg("-filter_complex", _SONG_GRAPH, "-map", "[out]", str(wav))
    _ffmpeg("-i", str(wav), "-c:a", "libmp3lame", str(mp3))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100:duration=4", str(mono))
    tagged_wav, tagged_mp3 = root / "tagged.wav", root / "tagged.mp3"
    _ffmpeg("-i", str(wav), *_TAGS, str(tagged_wav))
    _ffmpeg("-i", str(wav), *_TAGS, "-c:a", "libmp3lame", str(tagged_mp3))
    video = root / "song.mp4"
    picture = ["-f", "lavfi", "-i", f"color=c=0x3050a0:s=64x36:d={SONG_SECONDS}:r=4"]
    _ffmpeg(
        *picture,
        "-i",
        str(wav),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(video),
    )
    return Songs(wav, mp3, mono, tagged_wav, tagged_mp3, video)


@dataclass(frozen=True)
class Heard:
    """What a made WAV holds, measured by reading its samples rather than by asking ffmpeg."""

    seconds: float
    rate: int
    channels: int
    bits: int
    first_loud: float | None
    last_loud: float | None


def listen(path: Path) -> Heard:
    """Reads a 16-bit WAV and says where its first and last loud samples lie, in seconds."""
    with wave.open(str(path)) as sound:
        rate, channels, bits = sound.getframerate(), sound.getnchannels(), sound.getsampwidth() * 8
        frames = sound.getnframes()
        samples = struct.unpack(f"<{frames * channels}h", sound.readframes(frames))
    # The first channel is enough: the test songs carry the same tone on both.
    loud = [index for index, value in enumerate(samples[::channels]) if abs(value) > LOUD]
    first, last = (loud[0] / rate, loud[-1] / rate) if loud else (None, None)
    return Heard(frames / rate, rate, channels, bits, first, last)


def tags_of(path: Path) -> dict[str, object]:
    """Every tag ffprobe finds in a file, of its container and of its streams, by name."""
    shown = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams"]
    done = subprocess.run([*shown, str(path)], capture_output=True, check=True, timeout=30)
    document = json.loads(done.stdout)
    found: dict[str, object] = dict(document["format"].get("tags", {}))
    for stream in document["streams"]:
        found.update(stream.get("tags", {}))
    return found


class RecordingRunner:
    """The real ffmpeg and ffprobe, with every call and its time limit written down."""

    def __init__(self) -> None:
        self._real = SubprocessRunner()
        self.calls: list[tuple[str, float]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((Path(args[0]).name, timeout))
        return self._real.run(args, timeout)
