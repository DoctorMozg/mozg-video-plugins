"""The series look check of dvr-verify: frames read evenly across an episode and across a reference
of its series, compared by their luma histograms and their mean colour. A warning at most, since
two episodes differ by their content as well; the limits are UNTESTED on episodes. Needs numpy."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from dvrkit.cut_colour import COLOUR_SIDE, WindowColour, delta_e2000
from dvrkit.cut_frames import FrameSource, analysis_size
from dvrkit.master_frames import FrameReadError, Shape
from dvrkit.picture_metrics import luma
from dvrkit.verify_model import SERIES_LOOK, CheckResult, Finding, Footage, Level, MeasureError

LOG = logging.getLogger(__name__)

# A look belongs to the whole piece, so frames are read across all of it, not at one moment.
LOOK_SAMPLES = 24
LEVELS = 256
# Same-look episodes whose scenes differ read luma up to 8.8, another look 14.7 (16 runs, 2 series,
# 2026-11-19); a +0.05 brightness read 14.0 on a test clip. Colour: 0.2 to 2.4 against 3.2.
LUMA_SHIFT_LIMIT = 10.0
DELTA_E_LIMIT = 2.0


@dataclass(frozen=True)
class LookReading:
    """The sampled frames of one file: their mean Lab colour and the share of their pixels at each
    luma code value."""

    frames: int
    lab_mean: tuple[float, float, float]
    luma: NDArray[np.float64]


@dataclass(frozen=True)
class LookDistance:
    """The earth mover's distance of two luma histograms in code values of 0-255, and the
    CIEDE2000 of two mean colours."""

    luma_shift: float
    delta_e: float


def spread(count: int, samples: int = LOOK_SAMPLES) -> list[int]:
    """Up to `samples` frame numbers evenly across `count` frames, the first and last included."""
    if count < 1 or samples < 1:
        raise ValueError(f"need a frame and a sample at least, got {count} and {samples}")
    if count <= samples:
        return list(range(count))
    if samples == 1:
        return [0]
    return sorted({round(step * (count - 1) / (samples - 1)) for step in range(samples)})


def look_distance(one: LookReading, other: LookReading) -> LookDistance:
    shift = float(np.abs(np.cumsum(one.luma) - np.cumsum(other.luma)).sum())
    return LookDistance(shift, delta_e2000(one.lab_mean, other.lab_mean))


def _picture(footage: Footage) -> tuple[int, int, int]:
    """The picture's width, height and frame count, as ffprobe gives them."""
    video = footage.measures.facts().video
    name = footage.path.name
    if video is None or not video.width or not video.height:
        raise MeasureError(f"{name} has no picture to read")
    count = video.frames
    if count is None and video.duration_s is not None and video.avg_frame_rate is not None:
        count = int(video.duration_s * video.avg_frame_rate.value)
    if not count or count < 1:
        raise MeasureError(f"the frame count of {name} is not known")
    return video.width, video.height, count


class SeriesLook:
    """Reads the look of an episode and of its reference and judges how far apart they are."""

    def __init__(self, frames: FrameSource) -> None:
        if not callable(getattr(frames, "frames", None)):
            raise ValueError(f"the frame source must have frames, got {frames!r}")
        self._frames = frames

    def read(self, footage: Footage) -> LookReading:
        width, height, count = _picture(footage)
        width, height = analysis_size(width, height, COLOUR_SIDE)
        shape = Shape(width, height, f"scale={width}:{height}:flags=area")
        colour, levels = WindowColour(), np.zeros(LEVELS, np.int64)
        try:
            with self._frames.frames(footage.path, shape, spread(count)) as pictures:
                for _, picture in pictures:
                    colour.add(picture)
                    values = np.clip(np.rint(luma(picture)), 0, LEVELS - 1).astype(np.int64)
                    levels += np.bincount(values.reshape(-1), minlength=LEVELS)
        except FrameReadError as error:
            raise MeasureError(str(error)) from error
        if not colour.frames:
            raise MeasureError(f"no frame of {footage.path.name} could be read")
        return LookReading(colour.frames, colour.stats().lab_mean, levels / levels.sum())

    def check(self, episode: Footage, reference: Footage) -> CheckResult:
        try:
            distance = look_distance(self.read(episode), self.read(reference))
        except MeasureError as error:
            LOG.warning("the series look could not be read: %s", error)
            message = f"the look cannot be compared with the reference: {error}"
            unread = Finding(Level.WARN, "series_look_unmeasurable", message)
            return CheckResult(SERIES_LOOK, (unread,))
        LOG.info(
            "look of %s against %s: luma shift %.2f, ΔE2000 %.2f",
            episode.path.name,
            reference.path.name,
            distance.luma_shift,
            distance.delta_e,
        )
        return CheckResult(
            SERIES_LOOK,
            (
                _finding(
                    "series_look_luma",
                    "the luma histogram moved by {} code values from the reference's",
                    distance.luma_shift,
                    LUMA_SHIFT_LIMIT,
                ),
                _finding(
                    "series_look_colour",
                    "the mean colour lies ΔE2000 {} from the reference's",
                    distance.delta_e,
                    DELTA_E_LIMIT,
                ),
            ),
        )


def _finding(code: str, text: str, measured: float, limit: float) -> Finding:
    shown = round(measured, 2)
    wanted = f"up to {limit:g}"
    if measured <= limit:
        return Finding(Level.PASS, code, text.format(f"{shown:g}"), shown, wanted)
    message = f"{text.format(f'{shown:g}')}, over {limit:g}"
    return Finding(Level.WARN, code, message, shown, wanted)
