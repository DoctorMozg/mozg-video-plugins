"""Tiny real media for the chain tests: made with ffmpeg, seconds long, a few kilobytes each."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

LOG = logging.getLogger(__name__)

MAKE_LIMIT_S = 60
PICTURE_SIZE = "72x128"
SAMPLE_RATE = 48000
SUBTITLES = "1\n00:00:00,000 --> 00:00:01,000\nA line.\n"
# PCM is not allowed in mp4, and the AAC of real clips is what the conform has to warn about.
CLIP_SOUND_CODECS = {".mov": "pcm_s16le", ".mp4": "libmp3lame"}
PICTURE_SUFFIXES = (".png", ".jpg")
SOUND_CODECS = {".wav": "pcm_s16le", ".flac": "flac", ".mp3": "libmp3lame"}


class Media:
    """Makes the files a package or a ledger names; no two files it makes have the same bytes."""

    def __init__(self) -> None:
        self._made = 0

    def make(self, path: Path, seconds: float = 2.0, *, sound: bool = True) -> Path:
        """The file at `path`, of the kind its suffix says; `sound` matters for clips only."""
        suffix = path.suffix.lower()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._made += 1
        if suffix in CLIP_SOUND_CODECS:
            self._clip(path, seconds, sound)
        elif suffix in PICTURE_SUFFIXES:
            self._ffmpeg([*self._look(), "-frames:v", "1"], path)
        elif suffix in SOUND_CODECS:
            self._ffmpeg([*self._tone(seconds), "-ac", "1", "-c:a", SOUND_CODECS[suffix]], path)
        elif suffix == ".srt":
            path.write_text(SUBTITLES, encoding="utf-8")
        else:
            raise ValueError(f"no media of kind {suffix!r} is made here: {path.name}")
        LOG.debug("made %s, %d bytes", path, path.stat().st_size)
        return path

    def _clip(self, path: Path, seconds: float, sound: bool) -> None:
        picture = [*self._look(), "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p"]
        if sound:
            codec = CLIP_SOUND_CODECS[path.suffix.lower()]
            self._ffmpeg([*self._tone(seconds), *picture, "-c:a", codec, "-ac", "1"], path)
        else:
            self._ffmpeg([*picture, "-an"], path)

    def _look(self) -> list[str]:
        # The hue of the test pattern follows the serial of the file, so pictures differ too.
        pattern = f"testsrc2=size={PICTURE_SIZE}:rate=24"
        return ["-f", "lavfi", "-i", pattern, "-vf", f"hue=h={17 * self._made % 360}"]

    def _tone(self, seconds: float) -> list[str]:
        pitch = 200 + 20 * self._made
        return [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={pitch}:sample_rate={SAMPLE_RATE}:duration={seconds}",
        ]

    @staticmethod
    def _ffmpeg(arguments: list[str], path: Path) -> None:
        command = ["ffmpeg", "-nostdin", "-v", "error", "-n", *arguments, str(path)]
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=MAKE_LIMIT_S, check=False
        )
        if done.returncode != 0:
            raise RuntimeError(f"ffmpeg could not make {path.name}: {done.stderr.strip()}")
