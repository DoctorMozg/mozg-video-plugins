"""A picture's face of a person against their identity master: below the floor, it is held."""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

from falkit.face_frames import ColourFrame, face_frames
from falkit.face_identity import IdentityRules
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_process import ProcessRunner

LOG = logging.getLogger(__name__)

IDENTITY_KEY = "identity_unlike"
FrameSource = Callable[[Path, ProcessRunner], Generator[ColourFrame]]


@dataclass(frozen=True)
class IdentityMiss:
    """A face that sits too far from its person's identity master."""

    person: str
    label: str
    similarity: float
    floor: float

    @property
    def text(self) -> str:
        return (
            f"no face in the picture is the same person as {self.person} in the identity master "
            f"{self.label}: the closest scores {self.similarity:.2f} against it, under the floor "
            f"of {self.floor:.2f} (a starting value, not yet calibrated)"
        )

    @property
    def fix(self) -> str:
        return (
            f"Draw the face of {self.person} as the face in {self.label}, the identity master: "
            "the same face shape, eyes, nose, mouth, hairline and age, as that person; keep the "
            "pose, outfit and scene of this picture"
        )


@dataclass(frozen=True)
class MasterPicture:
    """One person's identity master, as a file the sheet already numbered."""

    person: str
    label: str
    path: Path


class IdentityGate:
    """Compares the faces of one picture with each person's master, by AuraFace."""

    def __init__(
        self,
        models: FaceModels,
        rules: IdentityRules,
        runner: ProcessRunner,
        frames: FrameSource = face_frames,
    ) -> None:
        self._models = models
        self._rules = rules
        self._runner = runner
        self._frames = frames

    def misses(
        self, picture: Path, masters: list[MasterPicture]
    ) -> tuple[list[IdentityMiss], list[str]]:
        """The persons whose master no face of the picture matches, and what could not be read."""
        notes: list[str] = []
        faces = self._faces_of(picture)
        found: list[IdentityMiss] = []
        if not faces:
            return found, [f"identity not measured: {picture.name} shows no face large enough"]
        for master in masters:
            own = self._master_face(master)
            if own is None:
                notes.append(f"identity not measured: {master.label} shows no face large enough")
                continue
            best = max(self._models.embedder.similarity(own, face) for face in faces)
            LOG.info("%s against %s of %s: %.3f", picture.name, master.label, master.person, best)
            if best < self._rules.identity_floor:
                found.append(
                    IdentityMiss(master.person, master.label, best, self._rules.identity_floor)
                )
        return found, notes

    def _faces_of(self, path: Path) -> list[object]:
        frame = self._first(path)
        if frame is None:
            return []
        return [self._models.embedder.embed(frame, box) for box in self._readable(frame)]

    def _master_face(self, master: MasterPicture) -> object | None:
        frame = self._first(master.path)
        boxes = [] if frame is None else self._readable(frame)
        if frame is None or not boxes:
            return None
        largest = max(boxes, key=lambda box: box.width * box.height)
        return self._models.embedder.embed(frame, largest)

    def _readable(self, frame: ColourFrame) -> list[FaceBox]:
        side = self._rules.min_face_side
        return [b for b in self._models.detector.detect(frame) if min(b.width, b.height) >= side]

    def _first(self, path: Path) -> ColourFrame | None:
        frames = self._frames(path, self._runner)
        try:
            return next(frames, None)
        finally:
            frames.close()
