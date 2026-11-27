"""Face models that replay one live run on the CC0 photo; boxes, points and similarities only."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from falkit.face_frames import ColourFrame
from falkit.face_models import FaceBox, FaceModels, face_box
from falkit.metrics_file import Method
from falkit.ml_packages import Weight


@dataclass(frozen=True)
class Photo:
    """The one photo the live tests read; it lives in the weights cache, never in git."""

    pin: Weight
    page: str


# Read 2026-11-05: the file page says CC0 1.0 (Flickr upload of 2018 by its photographer), no
# restrictions; Commons gives sha1 81c9358a908d9766ef8e9b2600fae80481b9304b, which the bytes match.
PHOTO = Photo(
    Weight(
        name="cc0-photo",
        file="couple-46867669051.jpg",
        url="https://upload.wikimedia.org/wikipedia/commons/6/60/Portrait_of_beautiful_young_couple"
        "_enjoying_nature_on_a_mountain_background._(46867669051).jpg",
        sha256="f4dbaa3d42d5714bbec1bc70ad12e5a9de0772ff46f053edb937cb86bf44b750",
        size=16_838_824,
        module="cv2",
        purpose="the live face tests",
        licence="CC0-1.0",
        read_on=date(2026, 11, 5),
    ),
    "https://commons.wikimedia.org/wiki/File:Portrait_of_beautiful_young_couple_enjoying_nature"
    "_on_a_mountain_background._(46867669051).jpg",
)

# The live run of 2026-11-05 (OpenCV 5.0.0, YuNet 2026may, AuraFace v1) on the photo shrunk by
# face_frames to two sizes. Face A is the left one, tilted, eyes closed; face B the right one.
LIVE_METHOD = (
    Method("yunet", "face_detection_yunet_2026may.onnx ebafce4e3c11"),
    Method("auraface", "glintr100.onnx a7933ea53301"),
    Method("opencv", "5.0.0"),
)
LIVE_ROWS: Mapping[tuple[int, int], Mapping[str, tuple[float, ...]]] = {
    (1920, 1280): {
        "A": (
            629.71,
            298.35,
            340.21,
            372.12,
            799.02,
            463.08,
            900.2,
            423.98,
            915.97,
            514.14,
            847.2,
            586.22,
            932.05,
            555.31,
            0.8772,
        ),
        "B": (
            828.38,
            144.88,
            284.45,
            413.99,
            868.48,
            347.96,
            959.57,
            306.12,
            911.38,
            416.13,
            930.26,
            473.02,
            1009.9,
            437.22,
            0.8668,
        ),
    },
    (960, 640): {
        "A": (
            302.24,
            118.51,
            199.4,
            217.97,
            386.89,
            215.03,
            446.89,
            189.18,
            447.92,
            242.56,
            418.95,
            292.19,
            465.05,
            271.39,
            0.8417,
        ),
        "B": (
            402.52,
            80.91,
            159.68,
            207.62,
            427.81,
            177.15,
            481.27,
            157.32,
            451.18,
            215.69,
            459.35,
            245.43,
            508.83,
            227.78,
            0.9089,
        ),
    },
}
# Named by face and frame width; one face at two sizes is the same person.
LIVE_SIMILARITY: Mapping[frozenset[str], float] = {
    frozenset({"A1920", "A960"}): 0.6242,
    frozenset({"A1920", "B1920"}): 0.2723,
    frozenset({"A1920", "B960"}): 0.2527,
    frozenset({"A960", "B1920"}): 0.5016,
    frozenset({"A960", "B960"}): 0.4872,
    frozenset({"B1920", "B960"}): 0.9295,
}


def live_boxes(size: tuple[int, int]) -> dict[str, FaceBox]:
    return {name: face_box(row) for name, row in LIVE_ROWS[size].items()}


class ReplayDetector:
    """Gives the boxes recorded for a frame of each size; any other size was never measured."""

    def __init__(self, boxes: Mapping[tuple[int, int], tuple[FaceBox, ...]]) -> None:
        self._boxes = dict(boxes)
        self.seen: list[ColourFrame] = []

    def detect(self, frame: ColourFrame) -> tuple[FaceBox, ...]:
        self.seen.append(frame)
        size = (frame.width, frame.height)
        if size not in self._boxes:
            raise AssertionError(f"no face was recorded for a frame of {size}")
        return self._boxes[size]


class TableEmbedder:
    """Names each known box and answers similarities from a table, the way the live run did."""

    def __init__(self, names: Mapping[FaceBox, str], table: Mapping[frozenset[str], float]) -> None:
        self._names = dict(names)
        self._table = dict(table)

    def embed(self, frame: ColourFrame, box: FaceBox) -> object:
        if box not in self._names:
            raise AssertionError(f"no face was recorded at {box}")
        return self._names[box]

    def similarity(self, first: object, second: object) -> float:
        if first == second:
            return 1.0
        pair = frozenset({str(first), str(second)})
        if pair not in self._table:
            raise AssertionError(f"no similarity was recorded for {sorted(pair)}")
        return self._table[pair]


def live_models() -> FaceModels:
    """The live run on the photo, replayed: two faces at either size and their similarities."""
    sizes = list(LIVE_ROWS)
    found = {size: live_boxes(size) for size in sizes}
    detector = ReplayDetector({size: tuple(found[size].values()) for size in sizes})
    names = {box: f"{name}{size[0]}" for size in sizes for name, box in found[size].items()}
    return FaceModels(detector, TableEmbedder(names, LIVE_SIMILARITY), LIVE_METHOD)
