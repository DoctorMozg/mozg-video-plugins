"""The sound either side of each cut on V1, read as the master streams past: the noise floor (the
10th percentile of 20 ms RMS) and the spectral centroid. A floor that jumps at a cut is reported,
never failed: a jump can be the edit's intent."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from dvrkit.audio_measure import SILENCE_DB, Audio
from dvrkit.probe_rules import QcFinding
from dvrkit.validate import is_number, require_whole

LOG = logging.getLogger(__name__)

FRAME_S = 0.02
FLOOR_PERCENTILE = 10
# Measured on one film's masters (2026-11-05): ten clean cuts moved the floor -2.2 to +3.7 dB, a
# take's own sound left on moved it +7.2; a quiet one (+4.2) hides under this. On 2026-11-19
# injected steps read within 0.1 dB, and 22 of 50 cuts of 8 masters (40 to 50 percent on two more
# films) moved over it, so films with music cuts warn often.
FLOOR_JUMP_DB = 6.0
# Policy, UNTESTED: how far either side of a cut is read; a nearer cut ends the stretch sooner.
SIDE_S = 1.0
# A side of fewer 20 ms frames makes no floor worth comparing.
MIN_FRAMES = 5
SOUND_FLOOR_JUMP = "sound_floor_jump"


@dataclass(frozen=True)
class Side:
    """One side of a cut: its noise floor in dBFS and its spectral centroid in Hz, 0 for silence."""

    floor_db: float
    centroid_hz: float


@dataclass(frozen=True)
class CutReading:
    """A cut at `at_s` and its two sides; a side the master does not hold enough of is None."""

    at_s: float
    before: Side | None
    after: Side | None


def side_of(samples: Audio, rate: int) -> Side | None:
    """The floor and centroid of a stretch of sound, every channel counted, so sound that is
    out of phase between them is never lost; None when the stretch is too short."""
    size = max(1, round(FRAME_S * rate))
    count = len(samples) // size
    if count < MIN_FRAMES:
        return None
    frames = samples[: count * size].reshape(count, size, -1)
    power = np.mean(frames * frames, axis=(1, 2))
    levels = np.full(count, SILENCE_DB)
    heard = power > 0
    levels[heard] = np.maximum(SILENCE_DB, 10 * np.log10(power[heard]))
    floor = float(np.percentile(levels, FLOOR_PERCENTILE))
    shaped = frames * np.hanning(size)[None, :, None]
    spectrum = np.sum(np.abs(np.fft.rfft(shaped, axis=1)) ** 2, axis=(0, 2))
    total = float(np.sum(spectrum))
    bins = np.fft.rfftfreq(size, 1 / rate)
    centroid = float(np.dot(bins, spectrum) / total) if total > 0 else 0.0
    return Side(floor, centroid)


@dataclass
class _Stretch:
    """Samples from `start` up to `end`, gathered block by block and read once all are in, so a
    long film holds a few seconds of sound at a time."""

    start: int
    end: int
    parts: list[Audio] = field(default_factory=list)
    read: Side | None = None
    done: bool = False

    def feed(self, block: Audio, offset: int, rate: int) -> None:
        low, high = max(self.start, offset), min(self.end, offset + len(block))
        if low < high:
            self.parts.append(block[low - offset : high - offset].copy())
        if not self.done and offset + len(block) >= self.end:
            self.close(rate)

    def close(self, rate: int) -> None:
        """Reads what has come in; a master that ends early leaves a stretch short."""
        if not self.done:
            held = np.concatenate(self.parts) if self.parts else np.zeros((0, 1))
            self.read = side_of(held, rate)
            self.parts.clear()
            self.done = True


class CutSound:
    """A sink for the master's blocks that reads both sides of each cut; a side ends at the next
    cut or SIDE_S from its own, whichever is nearer."""

    def __init__(self, cuts: Sequence[float], rate: int) -> None:
        self._rate = require_whole(rate, "the sample rate", least=1)
        if not all(is_number(cut) and cut > 0 for cut in cuts) or list(cuts) != sorted(set(cuts)):
            raise ValueError(f"cuts must be seconds after 0, rising, got {list(cuts)!r}")
        at = [round(cut * rate) for cut in cuts]
        reach = round(SIDE_S * rate)
        self._cuts = tuple(cuts)
        self._before = [
            _Stretch(max(at[n - 1] if n else 0, cut - reach), cut) for n, cut in enumerate(at)
        ]
        self._after = [
            _Stretch(cut, min(at[n + 1] if n + 1 < len(at) else cut + reach, cut + reach))
            for n, cut in enumerate(at)
        ]

    def feed(self, block: Audio, offset: int) -> None:
        for stretch in (*self._before, *self._after):
            if not stretch.done:
                stretch.feed(block, offset, self._rate)

    def readings(self) -> tuple[CutReading, ...]:
        for stretch in (*self._before, *self._after):
            stretch.close(self._rate)
        return tuple(
            CutReading(at, before.read, after.read)
            for at, before, after in zip(self._cuts, self._before, self._after, strict=True)
        )

    def findings(self) -> list[QcFinding]:
        """A warning for each cut whose floor moves more than FLOOR_JUMP_DB."""
        found: list[QcFinding] = []
        for reading in self.readings():
            before, after = reading.before, reading.after
            if before is None or after is None:
                LOG.info("cut at %.3f s: a side is too short to judge", reading.at_s)
                continue
            jump = after.floor_db - before.floor_db
            LOG.debug("cut at %.3f s: floor moves %+.1f dB", reading.at_s, jump)
            if abs(jump) > FLOOR_JUMP_DB:
                found.append(_jump(reading.at_s, before, after))
        LOG.info("cut sound: %d of %d cut(s) jump in noise floor", len(found), len(self._cuts))
        return found


def _jump(at_s: float, before: Side, after: Side) -> QcFinding:
    jump = after.floor_db - before.floor_db
    message = (
        f"the noise floor jumps {jump:+.1f} dB at the cut at {at_s:.3f} s "
        f"({_db(before.floor_db)} to {_db(after.floor_db)} dBFS, spectral centroid "
        f"{before.centroid_hz:.0f} to {after.centroid_hz:.0f} Hz); the {FLOOR_JUMP_DB:g} dB limit "
        "is measured on one film, UNTESTED beyond it"
    )
    LOG.warning("cut sound: %s: %s", SOUND_FLOOR_JUMP, message)
    return QcFinding("warn", SOUND_FLOOR_JUMP, message)


def _db(value: float) -> str:
    return "silence" if value <= SILENCE_DB or math.isinf(value) else f"{value:.1f}"
