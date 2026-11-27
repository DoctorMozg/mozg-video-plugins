"""A mouth reader that replays one live run of the Face Landmarker on the CC0 photo."""

from __future__ import annotations

from collections.abc import Mapping

from falkit.face_frames import ColourFrame
from falkit.metrics_file import Method
from falkit.mouth_models import Mouth, MouthModels

# The live run of 2026-11-05 (MediaPipe 1.2.2, face_landmarker float16 v1) on the photo of
# fakes_faces shrunk to two sizes, left face first. The same mouths read differently at half
# size (0.25 and 0.54 against 0.16 and 0.27): the opening is a noisy reading of one frame.
LIVE_MOUTH_METHOD = (
    Method("face_landmarker", "face_landmarker.task 64184e229b26"),
    Method("mediapipe", "1.2.2"),
)
LIVE_MOUTHS: Mapping[tuple[int, int], tuple[Mouth, ...]] = {
    (1920, 1280): (Mouth(915.45, 556.15, 102.41, 0.2503), Mouth(972.64, 441.65, 94.3, 0.5384)),
    (960, 640): (Mouth(449.97, 278.88, 60.73, 0.156), Mouth(482.64, 224.69, 61.57, 0.2692)),
}


class ReplayMouths:
    """Gives the mouths recorded for a frame of each size; any other size was never measured."""

    def __init__(self, mouths: Mapping[tuple[int, int], tuple[Mouth, ...]]) -> None:
        self._mouths = dict(mouths)
        self.seen: list[ColourFrame] = []

    def mouths(self, frame: ColourFrame) -> tuple[Mouth, ...]:
        self.seen.append(frame)
        size = (frame.width, frame.height)
        if size not in self._mouths:
            raise AssertionError(f"no mouth was recorded for a frame of {size}")
        return self._mouths[size]


def live_mouth_models() -> MouthModels:
    return MouthModels(ReplayMouths(LIVE_MOUTHS), LIVE_MOUTH_METHOD)
