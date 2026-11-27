"""Faces in a picture: YuNet from the weights cache behind a Protocol, so the checks that read
faces run on fakes without OpenCV."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol

import numpy as np
import numpy.typing as npt

from dvrkit.optional import require_package
from dvrkit.weights import WeightsCache, pinned_model, weights_dir

logger = logging.getLogger("dvrkit.faces")

# Height x width x 3, BGR, as OpenCV reads a picture.
Picture = npt.NDArray[np.uint8]

DETECTOR_MODEL = "yunet-2023mar"
FINDING = "finding faces"
# Under the vendor's default of 0.9 one CC0 photo of two people lost both faces at full HD
# (0.88 and 0.87, 2026-11-05); 0.8 was read on 50 takes of 5 films (2026-11-19): about 1 junk
# detection in 12 above it, about 3 real faces in 4 lost between 0.7 and 0.8. The rest are defaults.
SCORE_MIN = 0.8
NMS_THRESHOLD = 0.3
TOP_K = 5000
ROW_VALUES = 15
OPENCV_NEW_ENGINE = 5


@dataclass(frozen=True)
class FaceBox:
    """One face in pixels: its box, five points (right eye, left eye, nose tip, right and left
    mouth corners, as seen in the picture) and the detector's score."""

    x: float
    y: float
    width: float
    height: float
    points: tuple[tuple[float, float], ...]
    score: float


def face_box(row: Sequence[float]) -> FaceBox:
    """A face from one YuNet row: x, y, width, height, five points as x and y, then the score."""
    values = [float(value) for value in row]
    if len(values) != ROW_VALUES or not all(math.isfinite(value) for value in values):
        raise ValueError(f"a face row holds {ROW_VALUES} finite numbers, got {list(row)!r}")
    points = tuple(zip(values[4:14:2], values[5:14:2], strict=True))
    return FaceBox(values[0], values[1], values[2], values[3], points, values[14])


class FaceDetector(Protocol):
    """Finds the faces in one picture."""

    def detect(self, picture: Picture) -> tuple[FaceBox, ...]: ...


def _require_picture(picture: object) -> Picture:
    if (
        not isinstance(picture, np.ndarray)
        or picture.dtype != np.uint8
        or picture.ndim != 3
        or picture.shape[2] != 3
        or not picture.size
    ):
        shape = getattr(picture, "shape", type(picture).__name__)
        raise ValueError(f"a picture is a height x width x 3 array of uint8, got {shape}")
    return picture


@contextmanager
def _quiet_load(cv2: ModuleType) -> Iterator[None]:
    """OpenCV 5's own YuNet factory sets a target its new engine ignores, and warns of that on
    every load; only warnings are held back, and only on 5.x, while the model loads."""
    if int(str(cv2.__version__).split(".", 1)[0]) < OPENCV_NEW_ENGINE:
        yield
        return
    log = cv2.utils.logging
    level = log.getLogLevel()
    log.setLogLevel(log.LOG_LEVEL_ERROR)
    try:
        yield
    finally:
        log.setLogLevel(level)


class YuNetDetector:
    """YuNet through OpenCV's FaceDetectorYN; one detector is resized to each picture."""

    def __init__(self, model: Path, cv2: ModuleType) -> None:
        with _quiet_load(cv2):
            self._detector = cv2.FaceDetectorYN.create(
                str(model), "", (1, 1), SCORE_MIN, NMS_THRESHOLD, TOP_K
            )
        logger.info("YuNet loaded from %s (OpenCV %s)", model, cv2.__version__)

    @classmethod
    def cached(cls) -> YuNetDetector:
        """The detector on its pinned weights; OpenCV is checked before the weights are fetched."""
        cv2 = require_package("cv2", FINDING)
        model = pinned_model(DETECTOR_MODEL)
        (weights,) = model.files
        return cls(WeightsCache(weights_dir()).ensure(model) / weights.file, cv2)

    def detect(self, picture: Picture) -> tuple[FaceBox, ...]:
        height, width = _require_picture(picture).shape[:2]
        self._detector.setInputSize((width, height))
        _, rows = self._detector.detect(picture)
        found = () if rows is None else tuple(face_box(row) for row in rows)
        logger.debug("%d face(s) in a %dx%d picture", len(found), width, height)
        return found
