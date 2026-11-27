"""The package read the way the exports need it: by shot, by subject, and on the timeline."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Generic, TypeVar

from dramakit.package import (
    Asset,
    AudioCue,
    Character,
    Location,
    NarrationLine,
    Package,
    Prop,
    Shot,
)
from dramakit.package_terms import CueKind, DeliveryMode
from dramakit.shot_list import ListedShot, in_play_order
from dramakit.shot_states import plate_ids

T = TypeVar("T")
Lookup = Callable[[str], Character | Location | Prop | None]


class SubjectKind(StrEnum):
    """What an id of the bible names, which is what an asset can show."""

    CHARACTER = "character"
    LOCATION = "location"
    PROP = "prop"
    LOOK = "look"


@dataclass(frozen=True)
class Indexed(Generic[T]):
    """A part of the package with its place in its section, which is what a problem names."""

    index: int
    part: T
    section: str

    @property
    def path(self) -> str:
        return f"{self.section}[{self.index}]"


class PackageIndex:
    """Lookups over one package; the shots are listed in the order they play."""

    def __init__(self, package: Package) -> None:
        self.package = package
        self._lookups: tuple[tuple[SubjectKind, Lookup], ...] = (
            (SubjectKind.CHARACTER, package.character),
            (SubjectKind.LOCATION, package.location),
            (SubjectKind.PROP, package.prop),
            # A look is named by its wearer, and comes last so that no other id changes its kind.
            (SubjectKind.LOOK, package.wearer),
        )
        self.shots: list[ListedShot] = in_play_order(package)
        self.runtime_s = package.timeline.runtime_s
        self._state_plates = plate_ids(package)
        self.lines = [Indexed(i, line, "narration") for i, line in enumerate(package.narration)]
        self.assets = [Indexed(i, asset, "assets") for i, asset in enumerate(package.assets)]
        self.cues = [Indexed(i, cue, "audio_cues") for i, cue in enumerate(package.audio_cues)]
        self.overlays = [Indexed(i, each, "overlays") for i, each in enumerate(package.overlays)]

    def start_of(self, shot_id: str) -> float | None:
        """Where a shot begins on the timeline, or None for a shot that has no place on it: one
        the package lacks, or an insert that has no anchor.
        """
        shot = self.package.shot(shot_id)
        if shot is None or self.package.timeline.placement_fault(shot) is not None:
            return None
        return self.package.timeline.start_of(shot)

    def name_of(self, subject_id: str | None) -> str | None:
        """The name of a character, location or prop, or of the wearer for a look; else None."""
        if subject_id is None:
            return None
        named = (found for _, lookup in self._lookups if (found := lookup(subject_id)) is not None)
        return next((found.name for found in named), None)

    def kind_of(self, subject_id: str | None) -> SubjectKind | None:
        """Whether an id names a character, a location, a prop or a look, or None where none."""
        if subject_id is None:
            return None
        return next((kind for kind, find in self._lookups if find(subject_id) is not None), None)

    def cue_length_s(self, cue: AudioCue) -> float | None:
        """How long a cue lasts: the length of its range, else the length of the shot it is in."""
        if cue.range_s is not None:
            return cue.range_s.end_s - cue.range_s.start_s
        shot = None if cue.shot_id is None else self.package.shot(cue.shot_id)
        return None if shot is None else float(shot.planned_s)

    def shot_path(self, shot_id: str) -> str | None:
        return next((listed.path for listed in self.shots if listed.shot.id == shot_id), None)

    def lines_in(self, shot_id: str) -> list[Indexed[NarrationLine]]:
        return [line for line in self.lines if line.part.shot_id == shot_id]

    def lip_sync_lines_in(self, shot_id: str) -> list[Indexed[NarrationLine]]:
        return [
            line
            for line in self.lines_in(shot_id)
            if line.part.delivery_mode is DeliveryMode.LIP_SYNC
        ]

    def assets_of(self, subject_id: str) -> list[Indexed[Asset]]:
        """The plates of a subject. A frame opens or closes a take and is no plate of anyone, a
        source photo is only the input of the plates that name it, a face view goes only to
        the shots that show that side of the face, and a state plate goes only to the shots after
        its state starts, which pick it by `asset_named`.
        """
        return [
            asset
            for asset in self.assets
            if asset.part.subject_id == subject_id
            and not asset.part.is_frame
            and not asset.part.is_source_photo
            and not asset.part.is_face_view
            and asset.part.id not in self._state_plates
        ]

    def asset_named(self, asset_id: str) -> Indexed[Asset] | None:
        return next((asset for asset in self.assets if asset.part.id == asset_id), None)

    def opening_shot(self, frame_id: str) -> Shot | None:
        """The shot a first frame opens; where several name it, the one that plays first."""
        return self._first_shot(lambda shot: shot.first_frame == frame_id)

    def closing_shot(self, frame_id: str) -> Shot | None:
        """The shot a last frame closes; where several name it, the one that plays first."""
        return self._first_shot(lambda shot: shot.last_frame == frame_id)

    def _first_shot(self, wanted: Callable[[Shot], bool]) -> Shot | None:
        return next((listed.shot for listed in self.shots if wanted(listed.shot)), None)

    def cues_in(self, shot_id: str, *kinds: CueKind) -> list[Indexed[AudioCue]]:
        return [
            cue
            for cue in self.cues
            if cue.part.shot_id == shot_id and (not kinds or cue.part.kind in kinds)
        ]
