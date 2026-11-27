"""Tiny real media for tests that run ffmpeg and ffprobe: short, small, made in a temp folder."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import pytest

requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are needed to run the real programs",
)

MAKE_TIMEOUT_S = 60


@dataclass(frozen=True)
class ClipSpec:
    """A tiny test clip; the defaults make 1 s of 24 fps H.264 at 64x36 with no sound.

    `rate` is spelled the way ffmpeg takes it ("24", "30000/1001") and `colour` is the
    (primaries, transfer, matrix) triple of tags, None for an untagged clip. The three `*_args`
    tuples reach ffmpeg unchanged, so any odd case is one tuple away.
    """

    name: str = "clip.mp4"
    frames: int = 24
    rate: str = "24"
    size: tuple[int, int] = (64, 36)
    video_codec: str = "libx264"
    pix_fmt: str = "yuv420p"
    colour: tuple[str, str, str] | None = None
    gop: int | None = None
    audio_codec: str | None = None
    audio_rate: int = 48000
    audio_channels: int = 2
    video_args: tuple[str, ...] = ()
    audio_args: tuple[str, ...] = ()
    output_args: tuple[str, ...] = ()


def make_clip(folder: Path, spec: ClipSpec | None = None) -> Path:
    """Writes the clip into `folder` and gives its path; an existing file is never overwritten."""
    spec = spec or ClipSpec()
    if spec.frames < 1:
        raise ValueError(f"a clip needs at least one frame, got {spec.frames}")
    if "/" in spec.name or not spec.name:
        raise ValueError(f"name must be a plain file name, got {spec.name!r}")
    path = folder / spec.name
    # ffmpeg 6.1.1 answers "-n" on an existing output with a message and exit code 0.
    if path.exists():
        raise FileExistsError(f"{spec.name} already exists in {folder}")
    width, height = spec.size
    seconds = float(spec.frames / Fraction(spec.rate))

    command = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    command += ["-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate={spec.rate}"]
    if spec.audio_codec:
        sine = f"sine=frequency=440:sample_rate={spec.audio_rate}:duration={seconds:.6f}"
        command += ["-f", "lavfi", "-i", sine]
    command += ["-frames:v", str(spec.frames), "-c:v", spec.video_codec, "-pix_fmt", spec.pix_fmt]
    if spec.gop is not None:
        command += ["-g", str(spec.gop), "-keyint_min", str(spec.gop)]
        if spec.video_codec == "libx264":
            command += ["-sc_threshold", "0"]
    if spec.colour:
        primaries, transfer, matrix = spec.colour
        command += ["-color_primaries", primaries, "-color_trc", transfer, "-colorspace", matrix]
    command += list(spec.video_args)
    if spec.audio_codec:
        command += ["-c:a", spec.audio_codec, "-ac", str(spec.audio_channels)]
        command += ["-ar", str(spec.audio_rate), *spec.audio_args]
    else:
        command += ["-an"]
    command += [*spec.output_args, str(path)]

    done = subprocess.run(
        command, capture_output=True, text=True, timeout=MAKE_TIMEOUT_S, check=False
    )
    if done.returncode != 0:
        raise RuntimeError(f"ffmpeg could not make {spec.name}: {done.stderr.strip()}")
    return path
