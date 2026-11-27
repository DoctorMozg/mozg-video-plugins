"""The speech envelope of a file's sound: mono at 16 kHz, the RMS of each 10 ms window."""

from __future__ import annotations

import logging
import math
import sys
import tempfile
from array import array
from dataclasses import dataclass
from pathlib import Path

from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.errors import FalError
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.text import clipped, quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
# Speech moves at syllables of 100 ms or more; ten readings in each is enough to see one.
ENVELOPE_HZ = 100
WINDOW = SAMPLE_RATE // ENVELOPE_HZ
_FULL_SCALE = 32768
_SAMPLE_BYTES = 2
_SOUND_NAME = "sound.s16le"
_NO_SOUND = "matches no streams"


class AudioError(FalError):
    """ffmpeg could not hand over a file's sound, or the file has none."""


@dataclass(frozen=True)
class Envelope:
    """The RMS of each 10 ms window from the start of the sound read: 0 silent, 1 full scale."""

    values: tuple[float, ...]

    @property
    def seconds(self) -> float:
        return len(self.values) / ENVELOPE_HZ


def envelope_of(samples: bytes) -> Envelope:
    """The envelope of 16-bit little-endian mono samples; a last part window is left out."""
    if len(samples) % _SAMPLE_BYTES:
        raise AudioError(f"16-bit sound has an even number of bytes, got {len(samples)}")
    read = array("h")
    read.frombytes(samples)
    if sys.byteorder == "big":
        read.byteswap()
    values = []
    for start in range(0, len(read) - WINDOW + 1, WINDOW):
        window = read[start : start + WINDOW]
        values.append(math.sqrt(sum(value * value for value in window) / WINDOW) / _FULL_SCALE)
    return Envelope(tuple(values))


def _command(file: Path, target: Path, start_s: float | None, length_s: float | None) -> list[str]:
    # Seeking before the input is exact for sound and skips decoding what comes before.
    seek = [] if start_s is None else ["-ss", f"{start_s:.3f}"]
    cut = [] if length_s is None else ["-t", f"{length_s:.3f}"]
    return [
        FFMPEG,
        *["-nostdin", "-nostats", "-v", "error", "-protocol_whitelist", "file"],
        *seek,
        *["-i", str(file), *cut, "-map", "0:a:0", "-vn", "-sn", "-dn"],
        *["-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le"],
        *["-f", "s16le", "-y", str(target)],
    ]


def mono_samples(
    file: Path,
    runner: ProcessRunner,
    start_s: float | None = None,
    length_s: float | None = None,
) -> bytes:
    """The 16-bit mono samples at 16 kHz of the file's first sound stream, or of `length_s` of it
    from `start_s`."""
    if not isinstance(file, Path) or not file.is_file():
        raise ValueError(f"file must be a file, got {quoted(file)}")
    for name, value in (("start_s", start_s), ("length_s", length_s)):
        if value is not None and (not is_number(value) or value < 0):
            raise ValueError(f"{name} must be 0 or more seconds, got {quoted(value)}")
    with tempfile.TemporaryDirectory(prefix="falkit-sound-") as folder:
        target = Path(folder) / _SOUND_NAME
        done = runner.run(_command(file, target, start_s, length_s), SCAN_TIMEOUT_SECONDS)
        if done.returncode != 0 and _NO_SOUND in done.stderr:
            raise AudioError(f"{quoted(file.name)} has no sound")
        if done.returncode != 0:
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            raise AudioError(f"ffmpeg could not decode the sound of {quoted(file.name)}: {reason}")
        if not target.is_file():
            raise AudioError("ffmpeg finished but left no sound")
        return target.read_bytes()


def speech_envelope(
    file: Path,
    runner: ProcessRunner,
    start_s: float | None = None,
    length_s: float | None = None,
) -> Envelope:
    """The envelope of the file's first sound stream, or of `length_s` of it from `start_s`."""
    found = envelope_of(mono_samples(file, runner, start_s, length_s))
    LOG.info("%s: %.2f s of sound", file.name, found.seconds)
    return found
