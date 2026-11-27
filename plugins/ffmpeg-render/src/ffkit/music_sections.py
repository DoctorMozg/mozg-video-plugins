"""The sections of a track: steps in loudness and in spectral centroid, each snapped to a downbeat.

Every threshold below was measured on a handful of tracks (two with a hand-checked envelope) and
checked on 6 pop and electronic tracks of 45 s with injected gain steps (16 of 18 found within 1 s,
2026-11-19); it is UNTESTED on other genres, mixes and lengths: read the list as candidates for
the ear, not as a transcription of the song."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from ffkit import beats as beating

LOG = logging.getLogger(__name__)

HOP_S = 0.5
# Loudness is the mean of hop levels in dB over the windows before and after a point; both a short
# and a long window are averaged, because a pulsing intro fools the short one and a gap of a few
# seconds between a breakdown and its return is blurred by the long one.
SCALES_HOPS = (4, 8)
MIN_SIDE_HOPS = 4
# A hop under this level is silence; a hop is never scored lower than LEVEL_FLOOR_DB.
SOUND_DB = -55.0
LEVEL_FLOOR_DB = -60.0
LEVEL_STEP_DB = 5.0
# A change of timbre without a change of level: a step in the spectral centroid, in octaves.
CENTROID_STEP_OCT = 0.6
# Two steps of one kind closer than this are one event; the larger wins.
SEPARATION_S = 4.0
# The first seconds after the first sound are not scored: a fade-in climbs about as fast as a drop.
INTRO_S = 3.0
# A loud section is "over for good" when nothing later gets within this many dB of it again.
OUTRO_RECOVER_DB = 6.0

# A section is snapped to a downbeat only when one lies this near; a grid with a gap is not trusted.
SNAP_MAX_S = 1.0


@dataclass(frozen=True)
class Section:
    time_s: float
    kind: str
    step_db: float
    centroid_oct: float
    downbeat_s: float | None

    @property
    def landing_s(self) -> float:
        """Where to cut: the downbeat when the track has a grid, else the measured time."""
        return self.time_s if self.downbeat_s is None else self.downbeat_s


class SectionFinder:
    def find(self, samples: np.ndarray, downbeats: tuple[float, ...] = ()) -> list[Section]:
        """Sections in time order; empty when the track is steady or has under a few seconds."""
        level, centroid = self._hops(samples)
        sound = np.flatnonzero(level > SOUND_DB)
        if not len(sound):
            return []
        first, last = int(sound[0]) + int(INTRO_S / HOP_S), int(sound[-1]) + 1
        steps = self._steps(level, centroid, first, last)
        if steps is None:
            return []
        loud, tone = steps
        events = self._peaks(loud, LEVEL_STEP_DB)
        events += [e for e in self._peaks(tone, CENTROID_STEP_OCT) if not self._near(e, events)]
        sections = self._classify(sorted(events), loud, tone, level, last)
        LOG.info("%d section(s) found in %.1f s of sound", len(sections), (last - first) * HOP_S)
        return [self._snap(section, downbeats) for section in sections]

    @staticmethod
    def _hops(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        size = int(HOP_S * beating.RATE)
        count = len(samples) // size
        if count < 1:
            return np.empty(0), np.empty(0)
        frames = samples[: count * size].reshape(count, size)
        power = (frames**2).mean(axis=1) + 1e-12
        spectrum = np.abs(np.fft.rfft(frames * np.hanning(size), axis=1))
        pitch = np.fft.rfftfreq(size, 1 / beating.RATE)
        centroid = (spectrum * pitch).sum(axis=1) / (spectrum.sum(axis=1) + 1e-9)
        return np.maximum(10 * np.log10(power), LEVEL_FLOOR_DB), centroid

    @staticmethod
    def _steps(
        level: np.ndarray, centroid: np.ndarray, first: int, last: int
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """Per hop, the step in dB and in centroid octaves across it, windows kept inside
        [first, last); NaN where fewer than MIN_SIDE_HOPS hops lie on a side."""
        if last - first < 2 * MIN_SIDE_HOPS:
            return None
        tone = np.log2(np.maximum(centroid, 1.0))
        loud = np.full(len(level), np.nan)
        octaves = np.full(len(level), np.nan)
        for i in range(first + MIN_SIDE_HOPS, last - MIN_SIDE_HOPS + 1):
            dbs, oct_ = [], []
            for span in SCALES_HOPS:
                before, after = slice(max(i - span, first), i), slice(i, min(i + span, last))
                dbs.append(level[after].mean() - level[before].mean())
                oct_.append(tone[after].mean() - tone[before].mean())
            loud[i], octaves[i] = np.mean(dbs), np.mean(oct_)
        return loud, octaves

    @staticmethod
    def _peaks(score: np.ndarray, threshold: float) -> list[int]:
        """The hops of the largest steps of each sign, none within SEPARATION_S of a larger
        one of the same sign."""
        reach = int(SEPARATION_S / HOP_S)
        order = [i for i in np.argsort(-np.abs(np.nan_to_num(score))) if abs(score[i]) >= threshold]
        kept: list[int] = []
        for i in order:
            if all(np.sign(score[i]) != np.sign(score[j]) or abs(i - j) >= reach for j in kept):
                kept.append(int(i))
        return kept

    @staticmethod
    def _near(hop: int, events: list[int]) -> bool:
        reach = int(SEPARATION_S / HOP_S)
        return any(abs(hop - other) < reach for other in events)

    def _classify(
        self,
        events: list[int],
        loud: np.ndarray,
        tone: np.ndarray,
        level: np.ndarray,
        last: int,
    ) -> list[Section]:
        sections: list[Section] = []
        outro_from = last
        for hop in events:
            if hop >= outro_from:
                continue
            step = float(np.nan_to_num(loud[hop]))
            kind = "timbre change"
            if step >= LEVEL_STEP_DB:
                kind = "drop"
            elif step <= -LEVEL_STEP_DB:
                kind = "outro" if self._gone_for_good(level, hop, last) else "breakdown"
            if kind == "outro":
                outro_from = hop
            sections.append(Section(hop * HOP_S, kind, step, float(np.nan_to_num(tone[hop])), None))
        return sections

    @staticmethod
    def _gone_for_good(level: np.ndarray, hop: int, last: int) -> bool:
        span = SCALES_HOPS[-1]
        before = level[max(hop - span, 0) : hop].mean()
        later = [level[i : i + span].mean() for i in range(hop + span, last - span + 1)]
        return not later or max(later) < before - OUTRO_RECOVER_DB

    @staticmethod
    def _snap(section: Section, downbeats: tuple[float, ...]) -> Section:
        if not downbeats:
            return section
        near = min(downbeats, key=lambda t: abs(t - section.time_s))
        if abs(near - section.time_s) > SNAP_MAX_S:
            return section
        return Section(section.time_s, section.kind, section.step_db, section.centroid_oct, near)
