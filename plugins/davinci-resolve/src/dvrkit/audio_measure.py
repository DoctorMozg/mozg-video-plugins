"""Compares rendered sound with the sound a plan promises, so a mix is judged by what comes out,
not by what Resolve reports."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile

from dvrkit.validate import is_whole, require_number, require_text, require_whole

logger = logging.getLogger(__name__)

Audio = npt.NDArray[np.float64]

# Stereo only, a known limit: sound of another layout is refused and never folded down to fit.
CHANNELS = 2
# Stands for "identical", so that the logarithm of zero never reaches a report.
SILENCE_DB = -200.0


# Identity equality: comparing two sample arrays by value would raise on every ==.
@dataclass(frozen=True, eq=False)
class Component:
    """One item of the mix as it sounds alone: the render sample it starts on and what it adds."""

    label: str
    start: int
    samples: Audio

    def __post_init__(self) -> None:
        require_text(self.label, "the component label")
        if not is_whole(self.start):
            raise ValueError(f"{self.label} must start on a whole sample, got {self.start!r}")
        if self.start < 0:
            raise ValueError(f"{self.label} starts before the render, at sample {self.start}")
        _require_audio(self.samples, self.label)
        if len(self.samples) == 0:
            raise ValueError(f"{self.label} has no samples to add")

    @property
    def end(self) -> int:
        return self.start + len(self.samples)


def read_wav(path: Path, sample_rate: int) -> Audio:
    """A rendered file as floats; one of another rate or channel count is a wrong render,
    not something to convert."""
    sample_rate = require_whole(sample_rate, "the sample rate", least=1)
    try:
        samples = _decode(path, sample_rate)
    except ValueError as error:
        logger.error("render refused: %s", error)
        raise
    logger.info("read %s: %d samples at %d Hz", path, len(samples), sample_rate)
    return samples


def mix_down(
    length: int, components: Sequence[Component], scales: Sequence[float] | None = None
) -> Audio:
    """The components added up on `length` samples of silence, each times its scale
    (1 unless given)."""
    length = require_whole(length, "the render length")
    if scales is not None:
        if len(scales) != len(components):
            raise ValueError(f"{len(scales)} scales for {len(components)} components")
        for scale in scales:
            require_number(scale, "a scale")
    _require_inside(length, components)
    mixed = np.zeros((length, CHANNELS))
    for index, component in enumerate(components):
        scale = 1.0 if scales is None else scales[index]
        mixed[component.start : component.end] += scale * component.samples
    return mixed


def residual_db(actual: Audio, expected: Audio) -> float:
    """How loud what differs is next to what was expected, in dB: -200 for a match, 0 for none."""
    _require_comparable(actual, expected)
    wanted = float(np.sum(expected**2))
    if wanted == 0.0:
        raise ValueError("the expected sound is silent, so there is nothing to compare with")
    error = float(np.sum((actual - expected) ** 2))
    if error == 0.0:
        return SILENCE_DB
    return max(SILENCE_DB, 10 * math.log10(error / wanted))


def _decode(path: Path, sample_rate: int) -> Audio:
    if not path.is_file():
        raise ValueError(f"{path} cannot be read as sound: it is not an existing file")
    try:
        read, rate = soundfile.read(str(path), dtype="float64", always_2d=True)
    except soundfile.SoundFileError as error:
        raise ValueError(f"{path} cannot be read as sound: {error}") from error
    samples: Audio = np.asarray(read, dtype=np.float64)
    if rate != sample_rate or samples.shape[1] != CHANNELS:
        raise ValueError(
            f"{path} is {rate} Hz with {samples.shape[1]} channel(s); "
            f"expected {sample_rate} Hz with {CHANNELS}"
        )
    _require_audio(samples, str(path))
    return samples


def _require_audio(sound: Audio, name: str) -> None:
    if not isinstance(sound, np.ndarray) or sound.dtype != np.float64:
        found = getattr(sound, "dtype", type(sound).__name__)
        # Integer PCM would pass as numbers and read 90 dB too loud against full scale.
        raise ValueError(f"{name} must be a float64 array in full-scale units, got {found}")
    if sound.ndim != 2 or sound.shape[1] != CHANNELS:
        raise ValueError(f"{name} must hold {CHANNELS} channels, its shape is {sound.shape}")
    gaps = ~np.isfinite(sound)
    if gaps.any():
        # NaN would read as a perfect match: max() keeps the floor when the other side is NaN.
        first = int(np.argmax(gaps.any(axis=1)))
        raise ValueError(
            f"{name} holds {int(gaps.sum())} value(s) that are not finite, "
            f"the first at sample {first}"
        )


def _require_comparable(actual: Audio, expected: Audio) -> None:
    _require_audio(actual, "actual")
    _require_audio(expected, "expected")
    if actual.shape != expected.shape:
        raise ValueError(f"cannot compare sound of shape {actual.shape} with {expected.shape}")


def _require_inside(length: int, components: Sequence[Component]) -> None:
    for component in components:
        if component.end > length:
            raise ValueError(
                f"{component.label} runs to sample {component.end}, "
                f"past the {length} samples of the render"
            )
