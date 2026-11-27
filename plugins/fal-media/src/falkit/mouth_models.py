"""How open each mouth in a frame is: MediaPipe's Face Landmarker, imported only here.

The opening is the gap between the inner lips over the width between the mouth corners, so a
face near the camera and one far from it read alike.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from types import ModuleType
from typing import Protocol

from falkit.errors import FalError
from falkit.face_frames import ColourFrame
from falkit.metrics_file import Method
from falkit.ml_packages import MlData, require, shipped_ml
from falkit.ml_weights import WeightsCache

LOG = logging.getLogger(__name__)

PURPOSE = "falkit measure sound"
# The 478-point face mesh: the middle of the inner upper and lower lip, and the mouth corners.
UPPER_LIP, LOWER_LIP, RIGHT_CORNER, LEFT_CORNER = 13, 14, 61, 291
# A shot rarely holds more speakers than this; more faces cost time and change nothing read.
MAX_FACES = 4
# MediaPipe's own default for a face to be reported (kept; no frame of 28 on 14 wide takes held a
# face below it that the full-size frame read; the confidence itself was not varied).
MIN_FACE_CONFIDENCE = 0.5


class MouthModelError(FalError):
    """The Face Landmarker gave a mouth that cannot be read; the message says which."""


@dataclass(frozen=True)
class Mouth:
    """One mouth in frame pixels: its middle, its width, and its opening over that width."""

    x: float
    y: float
    width: float
    opening: float

    def __post_init__(self) -> None:
        values = (self.x, self.y, self.width, self.opening)
        if not all(math.isfinite(value) for value in values):
            raise ValueError(f"a mouth needs finite numbers, got {self!r}")
        if self.width <= 0 or self.opening < 0:
            raise ValueError(f"a mouth has a width and an opening of 0 or more, got {self!r}")


class MouthReader(Protocol):
    def mouths(self, frame: ColourFrame) -> tuple[Mouth, ...]:
        """Every mouth the model finds in the frame, in no set order."""


@dataclass(frozen=True)
class MouthModels:
    reader: MouthReader
    method: tuple[Method, ...]


def mouth_of(points: list[tuple[float, float]], width: int, height: int) -> Mouth:
    """The mouth of one face from its landmarks, each as shares of the frame's width and height."""
    if len(points) <= max(UPPER_LIP, LOWER_LIP, RIGHT_CORNER, LEFT_CORNER):
        raise MouthModelError(f"the Face Landmarker gave a face {len(points)} points")

    def at(index: int) -> tuple[float, float]:
        x, y = points[index]
        return x * width, y * height

    right, left = at(RIGHT_CORNER), at(LEFT_CORNER)
    across = math.dist(right, left)
    if across <= 0:
        raise MouthModelError("the Face Landmarker put both mouth corners on one point")
    gap = math.dist(at(UPPER_LIP), at(LOWER_LIP))
    return Mouth((right[0] + left[0]) / 2, (right[1] + left[1]) / 2, across, gap / across)


class LandmarkerMouths:
    """The Face Landmarker, each frame read on its own, as frames sampled from a take are."""

    def __init__(self, model: str, mediapipe: ModuleType, numpy: ModuleType) -> None:
        self._mediapipe = mediapipe
        self._numpy = numpy
        vision = mediapipe.tasks.vision
        options = vision.FaceLandmarkerOptions(
            base_options=mediapipe.tasks.BaseOptions(model_asset_path=model),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=MAX_FACES,
            min_face_detection_confidence=MIN_FACE_CONFIDENCE,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)

    def mouths(self, frame: ColourFrame) -> tuple[Mouth, ...]:
        numpy, mediapipe = self._numpy, self._mediapipe
        pixels = numpy.frombuffer(frame.pixels, numpy.uint8).reshape(frame.height, frame.width, 3)
        # The frames come in OpenCV's blue-green-red order; MediaPipe reads red-green-blue.
        rgb = numpy.ascontiguousarray(pixels[:, :, ::-1])
        found = self._landmarker.detect(mediapipe.Image(mediapipe.ImageFormat.SRGB, rgb))
        return tuple(
            mouth_of([(point.x, point.y) for point in face], frame.width, frame.height)
            for face in found.face_landmarks
        )


def open_mouth_models(cache: WeightsCache, data: MlData | None = None) -> MouthModels:
    """The Face Landmarker, its packages imported first so a missing one fetches nothing."""
    mediapipe = require("mediapipe", PURPOSE, data)
    numpy = require("numpy", PURPOSE, data)
    listed = shipped_ml() if data is None else data
    weight = listed.weight("face_landmarker")
    reader = LandmarkerMouths(str(cache.ensure(weight)), mediapipe, numpy)
    LOG.info("mouth model ready on MediaPipe %s", mediapipe.__version__)
    method = (
        Method("face_landmarker", f"{weight.file} {weight.sha256[:12]}"),
        Method("mediapipe", str(mediapipe.__version__)),
    )
    return MouthModels(reader, method)
