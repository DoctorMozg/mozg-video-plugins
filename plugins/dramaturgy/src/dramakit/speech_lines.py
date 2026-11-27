"""The voiced lines of a package and the shots they sit in, with the paths findings point at."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from dramakit.pacing import spoken_words
from dramakit.package import NarrationLine, Package, Shot
from dramakit.package_terms import DeliveryMode
from dramakit.subject import Unavailable

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class VoicedLine:
    """A narration line with its place in the package and the text the voice is given."""

    index: int
    line: NarrationLine

    @property
    def field(self) -> str:
        """The field the voice reads: the text made for speech, or the plain text without it."""
        return "text" if self.line.tts_text is None else "tts_text"

    @property
    def text(self) -> str:
        return self.line.text if self.line.tts_text is None else self.line.tts_text

    @property
    def path(self) -> str:
        return f"narration[{self.index}].{self.field}"

    @property
    def words(self) -> int:
        return spoken_words(self.text)

    @property
    def measured_s(self) -> float | None:
        """The length of the voiced file, where the package records it."""
        return self.line.measured_duration_s

    @property
    def is_lip_sync(self) -> bool:
        return self.line.delivery_mode is DeliveryMode.LIP_SYNC


def voiced_lines(package: Package) -> tuple[VoicedLine, ...]:
    return tuple(VoicedLine(index, line) for index, line in enumerate(package.narration))


def voiced_lines_to_judge(package: Package, what: str) -> tuple[VoicedLine, ...]:
    """The voiced lines of the package; a check with nothing to judge in them is skipped."""
    found = voiced_lines(package)
    if not found:
        raise Unavailable(f"the package has no narration line, so no {what} can be judged")
    return found


@dataclass(frozen=True)
class PlacedShot:
    """A shot with its place in the package."""

    index: int
    shot: Shot

    def path(self, field: str) -> str:
        return f"shots[{self.index}].{field}"


class ShotIndex:
    """The shots of a package by id; a line whose shot is missing is left to the reference check."""

    def __init__(self, package: Package) -> None:
        self._placed: dict[str, PlacedShot] = {}
        for index, shot in enumerate(package.shots):
            self._placed.setdefault(shot.id, PlacedShot(index, shot))

    def named(self, shot_id: str) -> PlacedShot | None:
        return self._placed.get(shot_id)

    def of(self, voiced: VoicedLine) -> PlacedShot | None:
        """The shot a line sits in, or None, with a warning, when the package has no such shot."""
        placed = self.named(voiced.line.shot_id)
        if placed is None:
            LOG.warning(
                "the narration line %s names the shot %s, which the package lacks; "
                "the line is left out of the shot checks",
                voiced.line.id,
                voiced.line.shot_id,
            )
        return placed

    def sitting(self, lines: Iterable[VoicedLine]) -> list[tuple[VoicedLine, PlacedShot]]:
        """The lines whose shot the package has, each with that shot, in the order given."""
        found = ((voiced, self.of(voiced)) for voiced in lines)
        return [(voiced, placed) for voiced, placed in found if placed is not None]
