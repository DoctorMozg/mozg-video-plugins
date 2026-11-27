"""A face detector that replays one live YuNet run on the CC0 photo: boxes, points and scores."""

from __future__ import annotations

from collections.abc import Mapping

from dvrkit.faces import FaceBox, Picture, face_box
from dvrkit.weights import PinnedFile

# Read 2026-11-05: the Commons file page says CC0 1.0 (a Flickr upload of 2018 by its
# photographer); the bytes match the sha1 Commons gives. It lives in the cache, never in git.
PHOTO = PinnedFile(
    file="couple-46867669051.jpg",
    url="https://upload.wikimedia.org/wikipedia/commons/6/60/Portrait_of_beautiful_young_couple"
    "_enjoying_nature_on_a_mountain_background._(46867669051).jpg",
    sha256="f4dbaa3d42d5714bbec1bc70ad12e5a9de0772ff46f053edb937cb86bf44b750",
    bytes=16_838_824,
)

# The live run of 2026-11-05 (OpenCV 5.0.0, YuNet 2023mar) on the photo shrunk with INTER_AREA,
# per size, faces left to right: the left one tilted with eyes closed, the right one upright.
LIVE_ROWS: Mapping[tuple[int, int], tuple[tuple[float, ...], ...]] = {
    (1920, 1280): (
        (629.29, 297.4, 339.68, 372.52, 797.41, 461.24, 900.01, 421.95, 915.04, 512.74, 846.25,
         585.68, 932.3, 554.47, 0.8787),
        (827.46, 144.64, 286.16, 415.15, 867.03, 348.08, 959.84, 306.23, 910.5, 416.75, 929.06,
         473.64, 1010.21, 437.85, 0.8662),
    ),
    (960, 640): (
        (302.85, 120.02, 198.05, 216.52, 387.01, 216.1, 445.86, 190.43, 447.09, 243.44, 418.59,
         292.39, 464.05, 271.79, 0.8471),
        (402.82, 82.01, 159.0, 206.54, 427.96, 177.35, 481.24, 157.74, 451.07, 215.53, 459.33,
         245.22, 508.49, 227.7, 0.9083),
    ),
}  # fmt: skip


def live_faces(size: tuple[int, int]) -> tuple[FaceBox, ...]:
    return tuple(face_box(row) for row in LIVE_ROWS[size])


class ReplayDetector:
    """Answers a picture of a recorded size with the faces of the live run; notes each size."""

    def __init__(self) -> None:
        self.sizes: list[tuple[int, int]] = []

    def detect(self, picture: Picture) -> tuple[FaceBox, ...]:
        height, width = picture.shape[:2]
        self.sizes.append((width, height))
        if (width, height) not in LIVE_ROWS:
            raise AssertionError(f"no live run was recorded at {width}x{height}")
        return live_faces((width, height))
