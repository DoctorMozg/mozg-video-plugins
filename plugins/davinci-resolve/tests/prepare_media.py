"""Tiny real media for the dvr-prepare tests: provider-like clips, odd sound and ways to inspect."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.probe import MediaFacts, MediaProber
from media_files import ClipSpec, make_clip

STEP_TIMEOUT_S = 60
FRAMES = 25
# 25 frames at 24 fps is 1.041667 s, which at 48 kHz is exactly 50000 samples.
SECONDS = FRAMES / 24
SAMPLES = 50000
DRIFT_FRAMES = 48
# A pause of 0.05 s from frame 24 on makes the stamps drift as those of a generator's clip do.
GAP = "setpts='PTS+if(gte(N,24),0.05/TB,0)'"
# The drifting kind of dvr-testmedia counts the length of its last packet in these ticks a second.
DRIFT_TICKS = 12288
AIGC = '{"Label":"1","ContentProducer":"test"}'


def ffmpeg(*args: str) -> None:
    """One ffmpeg call that must work; it never overwrites and says what went wrong."""
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-n", *args],
        capture_output=True,
        text=True,
        timeout=STEP_TIMEOUT_S,
        check=False,
    )
    if done.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {done.stderr.strip()}")


def provider_clip(folder: Path, name: str = "s1.mp4", rate: int = 44100, channels: int = 2) -> Path:
    """H.264 with AAC at `rate`, 25 frames, as a generator delivers it."""
    spec = ClipSpec(
        name=name, frames=FRAMES, audio_codec="aac", audio_rate=rate, audio_channels=channels
    )
    return make_clip(folder, spec)


def silent_clip(folder: Path, name: str = "silent.mp4") -> Path:
    return make_clip(folder, ClipSpec(name=name, frames=FRAMES))


def pcm_clip(folder: Path, name: str = "pcm.mov", rate: int = 48000) -> Path:
    """A clip that needs nothing when `rate` is the project's."""
    spec = ClipSpec(name=name, frames=FRAMES, audio_codec="pcm_s24le", audio_rate=rate)
    return make_clip(folder, spec)


def hevc_clip(folder: Path, name: str = "hevc.mp4", tag: str = "hev1") -> Path:
    """HEVC as Seedance writes it, tagged hev1, which Apple players do not open."""
    spec = ClipSpec(
        name=name,
        frames=FRAMES,
        video_codec="libx265",
        video_args=("-x265-params", "log-level=error", "-tag:v", tag),
        audio_codec="aac",
        audio_rate=48000,
    )
    return make_clip(folder, spec)


def aigc_clip(folder: Path, name: str = "kling.mp4") -> Path:
    """A clip with the AIGC container tag that Kling writes, and an ordinary title tag."""
    tags = (
        "-movflags",
        "+use_metadata_tags",
        "-metadata",
        f"AIGC={AIGC}",
        "-metadata",
        "title=Shot",
    )
    spec = ClipSpec(name=name, frames=FRAMES, audio_codec="aac", output_args=tags)
    return make_clip(folder, spec)


def drifted_clip(folder: Path, name: str = "drift.mp4", **changes: Any) -> Path:  # noqa: ANN401
    """48 frames whose stamps pause at frame 24: 24 fps nominal and about 23.5 on average."""
    base = ClipSpec(
        name=name,
        frames=DRIFT_FRAMES,
        video_args=("-vf", GAP, "-fps_mode", "vfr"),
        audio_codec="aac",
        audio_rate=48000,
    )
    return make_clip(folder, replace(base, **changes))


def late_last_clip(folder: Path, name: str, frames: int, extra_ticks: int) -> Path:
    """The drifting kind of dvr-testmedia: stamps on the 1/24 s grid, the last packet longer."""
    stretch = f"setts=duration='if(eq(N,{frames - 1}),DURATION+{extra_ticks},DURATION)'"
    video_args = ("-bf", "0", "-fps_mode", "passthrough", "-enc_time_base", f"1/{DRIFT_TICKS}")
    spec = ClipSpec(
        name=name,
        frames=frames,
        video_args=(*video_args, "-bsf:v", stretch),
        audio_codec="aac",
        audio_rate=48000,
    )
    return make_clip(folder, spec)


def held_tail_clip(folder: Path, name: str = "held.mp4") -> Path:
    """30 fps for a second, then 15 fps for two: ffprobe ends the length at the last stamp."""
    sources = ["-f", "lavfi", "-i", "testsrc2=size=64x36:rate=30:duration=1"]
    sources += ["-f", "lavfi", "-i", "testsrc2=size=64x36:rate=15:duration=2"]
    joined = ["-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-fps_mode", "vfr"]
    ffmpeg(*sources, *joined, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / name))
    return folder / name


def with_sound(
    folder: Path, name: str, seconds: float, *input_options: str, codec: str = "aac"
) -> Path:
    """The picture of a silent clip with a sine of `seconds`, for sound of another length."""
    picture = silent_clip(folder, f"picture_of_{name}")
    sine = f"sine=frequency=440:sample_rate=48000:duration={seconds:.6f}"
    target = folder / name
    sources = ["-i", str(picture), *input_options, "-f", "lavfi", "-i", sine]
    encoding = ["-c:v", "copy", "-c:a", codec, "-ac", "2", "-ar", "48000"]
    ffmpeg(*sources, "-map", "0:v", "-map", "1:a", *encoding, str(target))
    return target


def two_sounds_clip(folder: Path, name: str = "two.mp4") -> Path:
    """The picture of a silent clip with two sound streams: 440 Hz first, 880 Hz second."""
    picture = silent_clip(folder, f"picture_of_{name}")
    sources = ["-i", str(picture)]
    for pitch in (440, 880):
        sources += ["-f", "lavfi", "-i", f"sine=frequency={pitch}:sample_rate=48000:duration=1.3"]
    maps = ["-map", "0:v", "-map", "1:a", "-map", "2:a"]
    ffmpeg(*sources, *maps, "-c:v", "copy", "-c:a", "aac", str(folder / name))
    return folder / name


def webm_clip(folder: Path, name: str = "vp9.webm") -> Path:
    """A VP9 picture with Opus sound in WebM, which ffmpeg cannot copy into a MOV file."""
    sources = ["-f", "lavfi", "-i", "testsrc2=size=64x36:rate=24"]
    sources += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.5"]
    encoding = ["-frames:v", "12", "-c:v", "libvpx-vp9", "-c:a", "libopus"]
    ffmpeg(*sources, *encoding, str(folder / name))
    return folder / name


def stem_file(
    folder: Path, name: str, codec: str = "aac", rate: int = 44100, channels: int = 2
) -> Path:
    """Two seconds of a sine as a sound file; the extension of `name` picks the container."""
    sine = f"sine=frequency=440:sample_rate={rate}:duration=2.0"
    encoding = ["-c:a", codec, "-ac", str(channels), "-ar", str(rate)]
    ffmpeg("-f", "lavfi", "-i", sine, *encoding, str(folder / name))
    return folder / name


def decoded_sound(path: Path) -> bytes:
    """Every sample of the first sound stream as 24-bit little-endian PCM."""
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "s24le", "-"],
        capture_output=True,
        timeout=STEP_TIMEOUT_S,
        check=True,
    )
    return done.stdout


_TAG_QUERY = ("-show_entries", "stream=codec_tag_string", "-of", "csv=p=0")


def codec_tag(path: Path) -> str:
    """The four-letter tag of the first picture stream: hvc1 or hev1 for HEVC."""
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", *_TAG_QUERY, str(path)],
        capture_output=True,
        text=True,
        timeout=STEP_TIMEOUT_S,
        check=True,
    )
    return done.stdout.strip()


def probe(path: Path) -> MediaFacts:
    return MediaProber().probe(path)
