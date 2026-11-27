"""Fakes shared by the dvr-mix tests: a decoder that serves arrays in place of ffmpeg."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import numpy.typing as npt
from dvrkit.mix_sum import SumError, SumItem

Samples = npt.NDArray[np.float64]


@dataclass
class ArrayDecoder:
    """Writes the asked window of an array named by file, as atrim would; a str answer fails."""

    answers: Mapping[str, Samples | str]
    asked: list[str] = field(default_factory=list)
    targets: list[Path] = field(default_factory=list)

    def decode(self, item: SumItem, rate: int, target: Path) -> None:
        self.asked.append(item.label)
        self.targets.append(target)
        answer = self.answers[item.path.name]
        if isinstance(answer, str):
            raise SumError(answer)
        window = answer[item.source_start : item.source_start + item.length]
        window.astype("<f4").tofile(target)


def steady(value: float, samples: int = 1000, channels: int = 2) -> Samples:
    """A constant sound, so a level read anywhere inside it is known."""
    return np.full((samples, channels), value)
