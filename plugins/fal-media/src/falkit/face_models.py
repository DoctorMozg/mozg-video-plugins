"""YuNet finds faces and AuraFace embeds them, both through OpenCV's own runtime."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import Protocol

from falkit.errors import FalError
from falkit.face_frames import ColourFrame
from falkit.metrics_file import Method
from falkit.ml_packages import MlData, require, shipped_ml
from falkit.ml_weights import WeightsCache

LOG = logging.getLogger(__name__)

PURPOSE = "falkit measure faces"
# YuNet's five points, named from the person's side: their right eye is on the picture's left.
FACE_POINTS = ("right eye", "left eye", "nose tip", "right mouth corner", "left mouth corner")
# Under OpenCV's default of 0.9 a tilted, smiling pair lost both faces at full HD (live run,
# 2026-11-05: 0.88 and 0.87); 0.8 was read on 50 takes of 5 films (2026-11-19): about 1 junk
# detection in 12 above it, about 3 real faces in 4 lost between 0.7 and 0.8; on 28 frames of 14
# takes it read every face of 30 px at 640 or more and missed 8 to 15 px ones.
SCORE_FLOOR = 0.8
NMS_THRESHOLD = 0.3
TOP_K = 5000
# ArcFace's 112x112 five-point template, the crop insightface trains its recognisers on.
ARCFACE_TEMPLATE = (
    (38.2946, 51.6963),
    (73.5318, 51.5014),
    (56.0252, 71.7366),
    (41.5493, 92.3655),
    (70.7299, 92.2041),
)
CROP_SIDE = 112
# AuraFace's graph has no normalising layer, so insightface feeds it RGB scaled to -1..1.
PIXEL_HALF = 127.5
YUNET_ROW = 15


class FaceModelError(FalError):
    """A model could not read a face it was given; the message says which."""


@dataclass(frozen=True)
class FaceBox:
    """A face YuNet found: its box and five points in frame pixels, and its score from 0 to 1."""

    x: float
    y: float
    width: float
    height: float
    points: tuple[tuple[float, float], ...]
    score: float

    def __post_init__(self) -> None:
        if len(self.points) != len(FACE_POINTS):
            raise ValueError(f"a face has {len(FACE_POINTS)} points, got {len(self.points)}")
        numbers = [self.x, self.y, self.width, self.height, self.score]
        numbers += [value for point in self.points for value in point]
        if not all(math.isfinite(value) for value in numbers):
            raise ValueError(f"a face box needs finite numbers, got {self!r}")
        if self.width <= 0 or self.height <= 0 or not 0 <= self.score <= 1:
            raise ValueError(f"a face box needs a size and a score from 0 to 1, got {self!r}")


def face_box(row: Sequence[float]) -> FaceBox:
    """One row of YuNet's output: x, y, width, height, five points as x and y, then the score."""
    if len(row) != YUNET_ROW:
        raise FaceModelError(f"YuNet gave a row of {len(row)} numbers, not {YUNET_ROW}")
    values = [float(value) for value in row]
    points = tuple((values[at], values[at + 1]) for at in range(4, 14, 2))
    return FaceBox(values[0], values[1], values[2], values[3], points, values[14])


class FaceDetector(Protocol):
    def detect(self, frame: ColourFrame) -> tuple[FaceBox, ...]:
        """Every face in the frame above the score floor, as the model gives them."""


class FaceEmbedder(Protocol):
    def embed(self, frame: ColourFrame, box: FaceBox) -> object:
        """An opaque identity of the face; only `similarity` reads it."""

    def similarity(self, first: object, second: object) -> float:
        """The cosine similarity of two faces, from -1 to 1."""


@dataclass(frozen=True)
class FaceModels:
    detector: FaceDetector
    embedder: FaceEmbedder
    method: tuple[Method, ...]


def _image(numpy: ModuleType, frame: ColourFrame) -> object:
    return numpy.frombuffer(frame.pixels, numpy.uint8).reshape(frame.height, frame.width, 3)


class YunetDetector:
    """YuNet through `cv2.FaceDetectorYN`, set to each frame's size before it looks."""

    def __init__(self, model: str, cv2: ModuleType, numpy: ModuleType) -> None:
        self._numpy = numpy
        size = (CROP_SIDE, CROP_SIDE)
        self._detector = cv2.FaceDetectorYN.create(
            model, "", size, SCORE_FLOOR, NMS_THRESHOLD, TOP_K
        )

    def detect(self, frame: ColourFrame) -> tuple[FaceBox, ...]:
        self._detector.setInputSize((frame.width, frame.height))
        _, rows = self._detector.detect(_image(self._numpy, frame))
        # OpenCV answers None, not an empty array, when no face clears the floor.
        return () if rows is None else tuple(face_box(row) for row in rows.tolist())


class AuraFaceEmbedder:
    """AuraFace on the face aligned to the ArcFace template, through `cv2.dnn`."""

    def __init__(self, model: str, cv2: ModuleType, numpy: ModuleType) -> None:
        self._cv2 = cv2
        self._numpy = numpy
        self._net = cv2.dnn.readNetFromONNX(model)
        self._template = numpy.array(ARCFACE_TEMPLATE, numpy.float32)

    def embed(self, frame: ColourFrame, box: FaceBox) -> object:
        cv2, numpy = self._cv2, self._numpy
        points = numpy.array(box.points, numpy.float32)
        matrix, _ = cv2.estimateAffinePartial2D(points, self._template, method=cv2.LMEDS)
        if matrix is None:
            raise FaceModelError(
                f"the five points of the face at {box.x:.0f},{box.y:.0f} do not align"
            )
        crop = cv2.warpAffine(_image(numpy, frame), matrix, (CROP_SIDE, CROP_SIDE))
        mean = (PIXEL_HALF, PIXEL_HALF, PIXEL_HALF)
        blob = cv2.dnn.blobFromImage(
            crop, 1 / PIXEL_HALF, (CROP_SIDE, CROP_SIDE), mean, swapRB=True
        )
        self._net.setInput(blob)
        vector = self._net.forward()[0]
        length = float(numpy.linalg.norm(vector))
        if not math.isfinite(length) or length == 0:
            raise FaceModelError(f"AuraFace gave the face at {box.x:.0f},{box.y:.0f} no direction")
        return vector / length

    def similarity(self, first: object, second: object) -> float:
        return max(-1.0, min(1.0, float(self._numpy.dot(first, second))))


def open_face_models(cache: WeightsCache, data: MlData | None = None) -> FaceModels:
    """Both models, their packages imported first so a missing one fetches nothing."""
    cv2 = require("cv2", PURPOSE, data)
    numpy = require("numpy", PURPOSE, data)
    listed = shipped_ml() if data is None else data
    detector = YunetDetector(str(cache.ensure(listed.weight("yunet"))), cv2, numpy)
    embedder = AuraFaceEmbedder(str(cache.ensure(listed.weight("auraface"))), cv2, numpy)
    LOG.info("face models ready on OpenCV %s", cv2.__version__)
    method = (
        Method("yunet", _version(listed, "yunet")),
        Method("auraface", _version(listed, "auraface")),
        Method("opencv", str(cv2.__version__)),
    )
    return FaceModels(detector, embedder, method)


def _version(data: MlData, name: str) -> str:
    """The pinned file names the version: its sha256 prefix tells two files of one name apart."""
    weight = data.weight(name)
    return f"{weight.file} {weight.sha256[:12]}"
