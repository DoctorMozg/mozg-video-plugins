"""A speaker model that replays one live run of ECAPA on public-domain speech; values only."""

from __future__ import annotations

import struct
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from falkit.audio_envelope import SAMPLE_RATE, AudioError
from falkit.fetch_process import ProcessRunner
from falkit.metrics_file import Method
from falkit.ml_packages import Weight
from falkit.speaker_models import SpeakerModels, Speech

# Read 2026-11-05: LibriVox's weekly poetry of 2007-01-21, 34 readings of one poem. The item's
# licenseurl is Creative Commons' public domain mark; each file's sha1 matches the item's listing.
PAGE = "https://archive.org/details/jabberwocky_librivox"
_DOWNLOAD = "https://archive.org/download/jabberwocky_librivox"


def _clip(file: str, sha256: str, size: int) -> Weight:
    return Weight(
        name=file.removesuffix(".mp3"),
        file=file,
        url=f"{_DOWNLOAD}/{file}",
        sha256=sha256,
        size=size,
        module="speechbrain",
        purpose="the live speaker tests",
        licence="public domain",
        read_on=date(2026, 11, 5),
    )


# A1 and A2 are one reader's two readings, listed under the same initials; B1 is another's.
CLIPS: Mapping[str, Weight] = {
    "A1": _clip(
        "jabberwocky_carroll_sm_64kb.mp3",
        "67574a8d492e49d5d5b10f508d68b24efd7e8352f5506398a8718a94435d0ba1",
        771_888,
    ),
    "A2": _clip(
        "jabberwocky_carroll_sm_2_64kb.mp3",
        "777e4b14e480359384d1cd1e9136763005623b4b6fbb1ce71ed7bf65ce53b85d",
        981_077,
    ),
    "B1": _clip(
        "jabberwocky_carroll_zf_64kb.mp3",
        "40f0b601a2cac65c4247b877d884546d826de16e68a2c0c5889e20dff3c3d277",
        619_751,
    ),
}

# The live run of 2026-11-05 (speechbrain 1.1.1, ECAPA at 0f99f2d0, torch 2.11 on the CPU), each
# clip read as the measure reads a take: 16 kHz mono, cut to its speech, 87, 94 and 60 s of it.
LIVE_SPEAKER_METHOD = (
    Method("speechbrain/spkrec-ecapa-voxceleb", "0f99f2d0"),
    Method("speechbrain", "1.1.1"),
    Method("torch", "2.11.0+cu130"),
)
LIVE_SPEAKER_SIMILARITY: Mapping[frozenset[str], float] = {
    frozenset({"A1"}): 1.0,
    frozenset({"A1", "A2"}): 0.928,
    frozenset({"A1", "B1"}): 0.1086,
    frozenset({"A2", "B1"}): 0.105,
}


class ReplaySpeakers:
    """Answers by the sha256 of each sound's file, which stands for one of the recorded clips."""

    def __init__(
        self,
        clips: Mapping[str, str],
        similarity: Mapping[frozenset[str], float] = LIVE_SPEAKER_SIMILARITY,
    ) -> None:
        self._clips = dict(clips)
        self._similarity = dict(similarity)
        self.asked: list[tuple[str, str]] = []

    def similarity(self, speech: Speech, reference: Speech) -> float:
        first, second = self._label(speech), self._label(reference)
        self.asked.append((first, second))
        pair = frozenset({first, second})
        if pair not in self._similarity:
            raise AssertionError(f"no similarity was recorded for {sorted(pair)}")
        return self._similarity[pair]

    def _label(self, speech: Speech) -> str:
        if speech.sha256 not in self._clips:
            raise AssertionError(f"no recorded clip stands for the file {speech.sha256[:12]}")
        return self._clips[speech.sha256]


def live_speaker_models(clips: Mapping[str, str]) -> SpeakerModels:
    """The replay, with each file's sha256 standing for a recorded clip's label."""
    return SpeakerModels(ReplaySpeakers(clips), LIVE_SPEAKER_METHOD)


def level(amplitude: int, seconds: float) -> bytes:
    """16 kHz samples of a square wave whose RMS in every 10 ms window is `amplitude`."""
    count = round(seconds * SAMPLE_RATE)
    return struct.pack(f"<{count}h", *([amplitude, -amplitude] * (count // 2)))


class Samples:
    """The samples of each file by name, cut at the seconds asked; a missing name has no sound."""

    def __init__(self, by_name: Mapping[str, bytes]) -> None:
        self._by_name = dict(by_name)
        self.asked: list[tuple[str, float | None, float | None]] = []

    def __call__(
        self, path: Path, runner: ProcessRunner, start_s: float | None, length_s: float | None
    ) -> bytes:
        self.asked.append((path.name, start_s, length_s))
        if path.name not in self._by_name:
            raise AudioError(f"'{path.name}' has no sound")
        first = round((start_s or 0.0) * SAMPLE_RATE) * 2
        last = None if length_s is None else first + round(length_s * SAMPLE_RATE) * 2
        return self._by_name[path.name][first:last]
