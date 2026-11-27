"""Where a vocal stem sings or speaks: spans of voice read from the level of its sound alone,
against the loud voice of the whole stem and of the seconds around each moment."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from numpy.lib.stride_tricks import sliding_window_view

from dvrkit.validate import require_positive

logger = logging.getLogger("dvrkit.vocal_activity")

FloatArray = npt.NDArray[np.float64]

# The rule of an earlier pipeline: a window of level is voice when it is within BELOW_LOUD_DB of the
# loud voice (the 95th percentile of the levels) and above FLOOR_DBFS.
WINDOW_S = 0.05
LOUD_PERCENTILE = 95
BELOW_LOUD_DB = 26.0
FLOOR_DBFS = -50.0
# On one sung song (2026-11-05) that rule alone made the whole song one span: its pauses dropped 12
# to 34 dB under the singing around them, never under the song's threshold. So a window is voice
# only when it is also within LOCAL_BELOW_DB of the loud voice of LOCAL_REACH_S either side, and
# pauses over MERGE_GAP_S are kept. Measured on that one song, UNTESTED beyond it; a second song
# (2026-11-19) held: span starts within 0.07 s of timed lyrics on a 45 s excerpt. On 4 more songs
# without known spans silent stems gave 0 to 2 short spans, a leaky instrumental 28 and 20 s.
LOCAL_REACH_S = 5.0
LOCAL_BELOW_DB = 12.0
MERGE_GAP_S = 0.5
# A span shorter than this is dropped once the pauses are joined.
MIN_SPAN_S = 0.8
# Keeps the logarithm of digital silence finite.
_SILENCE_POWER = 1e-12
# Times are kept to the microsecond, so a gap of 30 windows of 0.05 s is 1.5 s and not more.
_DIGITS = 6


@dataclass(frozen=True)
class VoiceSpan:
    """Seconds from the start of the stem."""

    from_s: float
    to_s: float

    def __post_init__(self) -> None:
        if not 0 <= self.from_s < self.to_s:
            raise ValueError(f"a span starts at 0 s or later and ends after it starts, got {self}")


@dataclass(frozen=True)
class VoiceActivity:
    """The spans of voice, the loud voice of the whole stem and the threshold under it, in dB of
    full scale; the local threshold moves with the singing, so it is not kept."""

    spans: tuple[VoiceSpan, ...]
    loud_db: float
    threshold_db: float


def levels_db(samples: npt.NDArray[np.floating], width: int) -> FloatArray:
    """The mean power of each run of `width` frames in dB of full scale, every channel together;
    a short last run is averaged over the frames it has."""
    require_positive(width, "width")
    sound = np.asarray(samples, dtype=np.float64)
    if sound.ndim == 1:
        sound = sound[:, np.newaxis]
    if sound.ndim != 2 or sound.size == 0:
        raise ValueError(
            f"samples must be (frames,) or (frames, channels), not empty: {sound.shape}"
        )
    frames, channels = sound.shape
    count = -(-frames // width)
    padded = np.zeros((count * width, channels))
    padded[:frames] = sound
    power = (padded**2).reshape(count, width * channels).sum(axis=1)
    filled = np.full(count, width * channels, dtype=np.float64)
    filled[-1] = (frames - (count - 1) * width) * channels
    return np.asarray(10 * np.log10(power / filled + _SILENCE_POWER), dtype=np.float64)


def _runs(voiced: npt.NDArray[np.bool_], window_s: float, duration_s: float) -> list[list[float]]:
    edges = np.diff(np.concatenate(([0], voiced.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    return [
        [round(float(start) * window_s, _DIGITS), round(min(end * window_s, duration_s), _DIGITS)]
        for start, end in zip(starts, ends, strict=True)
    ]


def local_loud(levels: FloatArray, reach: int) -> FloatArray:
    """The loud voice (LOUD_PERCENTILE) of the `reach` windows either side of each window; the
    first and last window stand in for the stem past its ends."""
    if reach < 0:
        raise ValueError(f"the reach must be 0 windows or more, got {reach}")
    around = sliding_window_view(np.pad(levels, reach, mode="edge"), 2 * reach + 1)
    return np.asarray(
        np.percentile(around, LOUD_PERCENTILE, axis=1, method="lower"), dtype=np.float64
    )


def vocal_map(levels: FloatArray, window_s: float, duration_s: float) -> VoiceActivity:
    """The spans of voice in `levels` of `window_s` each, the last cut at `duration_s`."""
    require_positive(window_s, "window_s")
    require_positive(duration_s, "duration_s")
    if levels.size == 0 or not np.all(np.isfinite(levels)):
        raise ValueError("the levels must be finite and not empty")
    loud = float(np.percentile(levels, LOUD_PERCENTILE, method="lower"))
    threshold = max(loud - BELOW_LOUD_DB, FLOOR_DBFS)
    near = local_loud(levels, round(LOCAL_REACH_S / window_s)) - LOCAL_BELOW_DB
    merged: list[list[float]] = []
    for run in _runs(levels >= np.maximum(threshold, near), window_s, duration_s):
        if merged and round(run[0] - merged[-1][1], _DIGITS) <= MERGE_GAP_S:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    spans = tuple(
        VoiceSpan(start, end) for start, end in merged if round(end - start, _DIGITS) >= MIN_SPAN_S
    )
    logger.info(
        "loud voice at %.1f dB, threshold %.1f dB: %d span(s) of voice", loud, threshold, len(spans)
    )
    return VoiceActivity(spans, loud, threshold)


def vocal_activity(samples: npt.NDArray[np.floating], rate: int) -> VoiceActivity:
    """The spans of voice in a stem's samples, (frames,) or (frames, channels) at `rate`."""
    require_positive(rate, "rate")
    width = max(1, round(WINDOW_S * rate))
    levels = levels_db(samples, width)
    return vocal_map(levels, width / rate, len(samples) / rate)
