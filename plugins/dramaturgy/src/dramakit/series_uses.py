"""The library items a package names by id, found in the bible, each of the kind the place needs."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypeVar

from dramakit.package_terms import CueKind
from dramakit.series_items import (
    LibraryFootage,
    LibraryGraphic,
    LibraryItem,
    LibraryMusic,
    LibrarySound,
    LibraryVoice,
)
from dramakit.series_model import Library
from dramakit.series_terms import GraphicKind, SoundKind

Item = TypeVar("Item", bound=LibraryItem)


class UnknownLibraryItem(LookupError):
    """The id names nothing in the library, or an item of another kind than the place needs."""


class LibraryUses:
    def __init__(self, library: Library) -> None:
        self._library = library

    def sound(self, cue_kind: CueKind, item_id: str) -> LibraryMusic | LibrarySound:
        """The music of a music cue, else the sound effect or ambience of that kind."""
        if cue_kind is CueKind.MUSIC:
            return self._one(self._library.music, item_id, "music")
        if cue_kind is CueKind.SILENCE:
            raise UnknownLibraryItem(f"a silence cue plays no file, so it names no {item_id!r}")
        want = SoundKind.SFX if cue_kind is CueKind.SFX else SoundKind.AMBIENCE
        found = self._one(self._library.sounds, item_id, f"{want.value} sound")
        if found.kind is not want:
            raise UnknownLibraryItem(
                f"{item_id!r} is a library {found.kind.value}, and a {cue_kind.value} cue plays "
                f"a {want.value}"
            )
        return found

    def voices_of(self, character: str, model: str) -> list[LibraryVoice]:
        """The library voices of a character made for a voice model, named without its revision."""
        return [
            each
            for each in self._library.voices
            if each.character == character and each.profile.partition("@")[0] == model
        ]

    def footage(self, item_id: str) -> LibraryFootage:
        return self._one(self._library.footage, item_id, "footage")

    def logo(self, item_id: str) -> LibraryGraphic:
        return self._graphic(item_id, GraphicKind.LOGO)

    def template(self, item_id: str, fields: Iterable[str]) -> LibraryGraphic:
        """The title template, whose slots after the first are the ones `fields` may fill."""
        found = self._graphic(item_id, GraphicKind.TITLE_TEMPLATE)
        unknown = sorted(set(fields) - set(found.fields[1:]))
        if unknown:
            raise UnknownLibraryItem(
                f"the title template {item_id!r} has no slot {', '.join(unknown)} after its "
                f"first; its slots: {', '.join(found.fields)}"
            )
        return found

    def _graphic(self, item_id: str, kind: GraphicKind) -> LibraryGraphic:
        found = self._one(self._library.graphics, item_id, kind.value.replace("_", " "))
        if found.kind is not kind:
            raise UnknownLibraryItem(
                f"{item_id!r} is a library {found.kind.value.replace('_', ' ')}, not a "
                f"{kind.value.replace('_', ' ')}"
            )
        return found

    @staticmethod
    def _one(items: Iterable[Item], item_id: str, what: str) -> Item:
        found = next((each for each in items if each.id == item_id), None)
        if found is None:
            raise UnknownLibraryItem(f"the series library has no {what} {item_id!r}")
        return found
