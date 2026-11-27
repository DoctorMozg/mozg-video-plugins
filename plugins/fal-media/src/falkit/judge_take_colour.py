"""Colour measured over the frames of a take, written as sheet lines: each person's face against
their face pictures, and the whole picture against the take's first frame. A figure gone black
and white passed the judge's own look, which reads a grey face in a dark frame as shadow."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import ModuleType

from falkit.face_frames import ColourFrame
from falkit.face_identity import REFLECTION, IdentityRules, IdentityScorer, Person, SampledFace
from falkit.face_models import FaceBox, FaceModels
from falkit.judge_colour import ColourCheck, Region, face_region
from falkit.ml_packages import require

LOG = logging.getLogger(__name__)

PURPOSE = "the colour of a take"
# UNTESTED: the lowest share of the first frame's colour that the whole picture may keep. The
# frames of the one set measured kept 0.55 or more, and no whole picture of it had gone grey.
WHOLE_MIN_SHARE = 0.4
# Mean saturation, 0 to 1, under which a picture or a face has no colour to lose (UNTESTED).
MIN_SOURCE = 0.03
MEASURE = "measured colour"


@dataclass(frozen=True)
class _Reference:
    label: str
    identity: object
    saturation: float


@dataclass(frozen=True)
class _Low:
    share: float
    seconds: float
    frames: int


class TakeColour:
    """Lines for the sheet's notes; none where every colour holds, as the sheet is then unchanged.

    Without face models only the whole picture is measured.
    """

    def __init__(
        self,
        models: FaceModels | None,
        rules: IdentityRules,
        check: ColourCheck,
        numpy: ModuleType | None = None,
    ) -> None:
        self._models = models
        self._rules = rules
        self._check = check
        self._np = numpy if numpy is not None else require("numpy", PURPOSE)

    def _models_in_use(self) -> FaceModels:
        if self._models is None:
            raise ValueError("no face models were given")
        return self._models

    def saturation(self, frame: ColourFrame, region: Region | None = None) -> float:
        """The mean of (largest - smallest channel) over the largest, 0 for grey, of a region."""
        shape = (frame.height, frame.width, 3)
        pixels = self._np.frombuffer(frame.pixels, dtype=self._np.uint8).reshape(shape)
        if region is not None:
            top, left = int(region.top * frame.height), int(region.left * frame.width)
            bottom = max(top + 1, round((region.top + region.height) * frame.height))
            right = max(left + 1, round((region.left + region.width) * frame.width))
            pixels = pixels[top:bottom, left:right]
        high = pixels.max(axis=2).astype(self._np.float32)
        low = pixels.min(axis=2).astype(self._np.float32)
        return float(((high - low) / self._np.maximum(high, 1.0)).mean())

    def lines(
        self,
        take: Iterable[ColourFrame],
        people: Mapping[str, Sequence[tuple[str, ColourFrame]]],
    ) -> list[str]:
        """What the take lost of its colour, from its frames in order and, for each person, the
        labelled frames of the pictures that show their face."""
        if people and self._models is None:
            raise ValueError(
                "the faces of a take are measured with face models, and none were given"
            )
        references = {name: self._references(pictures) for name, pictures in people.items()}
        shown = [
            Person(name, tuple(each.identity for each in refs)) for name, refs in references.items()
        ]
        whole: list[tuple[float, float]] = []
        samples: list[SampledFace] = []
        faces: dict[int, float] = {}
        for frame in take:
            whole.append((frame.seconds, self.saturation(frame)))
            for sample, saturation in self._faces_of(frame) if people else ():
                samples.append(sample)
                faces[id(sample)] = saturation
        found = self._whole_picture(whole)
        if self._models is None:
            return found
        grouped = IdentityScorer(self._models.embedder, self._rules).grouped(samples, shown)
        for entry, own in grouped:
            name = entry.get("person")
            flags = entry.get("flags")
            if (
                not isinstance(name, str)
                or not own
                or (isinstance(flags, list) and REFLECTION in flags)
            ):
                continue
            found += self._face_of(
                name, references[name], [(each.seconds, faces[id(each)]) for each in own]
            )
        LOG.info("%d colour line(s) over %d frames", len(found), len(whole))
        return found

    def _references(self, pictures: Sequence[tuple[str, ColourFrame]]) -> list[_Reference]:
        found: list[_Reference] = []
        for label, frame in pictures:
            box = self._largest(frame)
            region = None if box is None else face_region(frame, box)
            if box is None or region is None:
                continue
            found.append(
                _Reference(
                    label,
                    self._models_in_use().embedder.embed(frame, box),
                    self.saturation(frame, region),
                )
            )
        return found

    def _largest(self, frame: ColourFrame) -> FaceBox | None:
        side = self._rules.min_face_side
        wide = [
            b
            for b in self._models_in_use().detector.detect(frame)
            if min(b.width, b.height) >= side
        ]
        return max(wide, key=lambda box: box.width * box.height, default=None)

    def _faces_of(self, frame: ColourFrame) -> Iterable[tuple[SampledFace, float]]:
        for box in self._models_in_use().detector.detect(frame):
            region = face_region(frame, box)
            if region is None or min(box.width, box.height) < self._rules.min_face_side:
                continue
            sample = SampledFace(
                frame.seconds, box, self._models_in_use().embedder.embed(frame, box)
            )
            yield sample, self.saturation(frame, region)

    def _whole_picture(self, whole: Sequence[tuple[float, float]]) -> list[str]:
        if len(whole) < 2 or whole[0][1] <= MIN_SOURCE:
            return []
        first = whole[0][1]
        seconds, lowest = min(whole[1:], key=lambda each: each[1])
        low = _Low(lowest / first, seconds, len(whole))
        if low.share >= WHOLE_MIN_SHARE:
            return []
        return [
            f"{MEASURE}: the whole picture holds {_percent(low.share)} of the colour of the first "
            f"frame at {low.seconds:g} s, the lowest of {low.frames} frames"
        ]

    def _face_of(
        self, name: str, references: Sequence[_Reference], seen: Sequence[tuple[float, float]]
    ) -> list[str]:
        best = max(references, key=lambda each: each.saturation, default=None)
        if best is None or best.saturation <= MIN_SOURCE:
            return []
        seconds, lowest = min(seen, key=lambda each: each[1])
        share = lowest / best.saturation
        if share >= self._check.min_share:
            return []
        return [
            f"{MEASURE}: the face of {name} holds {_percent(share)} of the colour of their face in "
            f"{best.label} at {seconds:g} s, the lowest of {len(seen)} frames"
        ]


def _percent(share: float) -> str:
    return f"{round(share * 100)} percent"
