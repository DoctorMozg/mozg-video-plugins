"""`--caption-places FILE`: moves some caption cues of the manifest off a face or a graphic.

The file names shots and cues; a cue's own entry wins over its shot's. Example:
{"shots": {"s04": {"position": "top"}}, "cues": {"cap_7_1": {"position": "top", "margin_v": 300}}}
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ffkit.errors import FfkitError
from ffkit.manifest import Manifest

LOG = logging.getLogger(__name__)

Position = Literal["top", "bottom"]
POSITIONS: tuple[Position, ...] = ("top", "bottom")
# ASS numpad alignment: 8 is top centre, 2 bottom centre.
ALIGNMENT = {"top": 8, "bottom": 2}
_FIELDS = {"position", "margin_v"}


class PlacesError(FfkitError):
    """A caption places file that cannot be used as written."""


@dataclass(frozen=True)
class Place:
    position: Position
    # None keeps the style's margin at the bottom, or the top zone's margin at the top.
    margin_v: int | None = None


@dataclass(frozen=True)
class CaptionPlaces:
    shots: Mapping[str, Place]
    cues: Mapping[str, Place]

    def of(self, cue_id: str, shot_id: str) -> Place | None:
        """Where one cue sits, or None where the file leaves it at the style's place."""
        return self.cues.get(cue_id) or self.shots.get(shot_id)

    @property
    def count(self) -> int:
        return len(self.shots) + len(self.cues)


def _place(where: str, value: object) -> Place:
    if not isinstance(value, dict):
        raise PlacesError(f"{where} must be an object with position and margin_v")
    unknown = sorted(set(value) - _FIELDS)
    if unknown:
        raise PlacesError(f"{where} has unknown field(s) {', '.join(unknown)}")
    position = value.get("position", "bottom")
    if position not in POSITIONS:
        raise PlacesError(f"{where}.position must be top or bottom, got {position!r}")
    margin = value.get("margin_v")
    if margin is not None and (isinstance(margin, bool) or not isinstance(margin, int)):
        raise PlacesError(f"{where}.margin_v must be whole pixels, got {margin!r}")
    if margin is not None and margin < 0:
        raise PlacesError(f"{where}.margin_v must be 0 or more, got {margin}")
    return Place(cast(Position, position), margin)


def _section(
    path: Path, document: Mapping[str, object], name: str, known: set[str]
) -> dict[str, Place]:
    section = document.get(name, {})
    if not isinstance(section, dict):
        raise PlacesError(f"{path}: {name} must be an object keyed by id")
    missing = sorted(set(section) - known)
    if missing:
        raise PlacesError(
            f"{path}: the manifest has no {name[:-1]} {', '.join(missing)} "
            f"(it has {', '.join(sorted(known)) or 'none'})"
        )
    return {key: _place(f"{path}: {name}.{key}", value) for key, value in section.items()}


def load_places(path: Path, manifest: Manifest) -> CaptionPlaces:
    """Reads and checks the file against the manifest's shots and caption cues."""
    if not manifest.captions:
        raise PlacesError(f"{path}: the manifest has no caption cues to place")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise PlacesError(f"cannot read the caption places {path}: {error}") from error
    if not isinstance(document, dict):
        raise PlacesError(f"{path} must hold an object with shots and cues")
    unknown = sorted(set(document) - {"shots", "cues"})
    if unknown:
        raise PlacesError(f"{path} has unknown key(s) {', '.join(unknown)}; use shots and cues")
    places = CaptionPlaces(
        _section(path, document, "shots", {shot.shot_id for shot in manifest.shots}),
        _section(path, document, "cues", {cue.cue_id for cue in manifest.captions}),
    )
    LOG.info("%s places %d shot(s) and %d cue(s)", path, len(places.shots), len(places.cues))
    return places
