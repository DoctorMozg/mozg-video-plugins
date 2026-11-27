"""The files a series library keeps beside its plates: music, sounds, footage, graphics and
voices, each as the bible records it."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.fields import Fields
from dramakit.package import KeptFile
from dramakit.package_loader import read_kept_file
from dramakit.series_terms import GraphicKind, MusicRole, SoundKind, VoiceOrigin


@dataclass(frozen=True, kw_only=True)
class FrameSize:
    width: int
    height: int


@dataclass(frozen=True, kw_only=True)
class LibraryItem:
    """What every kept file has: an id the episodes name it by, and where it came from."""

    id: str
    file: str
    sha256: str
    made_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class LibraryMusic(LibraryItem):
    role: MusicRole
    length_s: float
    loudness_lufs: float
    rights: str | None = None


@dataclass(frozen=True, kw_only=True)
class LibrarySound(LibraryItem):
    kind: SoundKind
    length_s: float
    place: str | None = None


@dataclass(frozen=True, kw_only=True)
class LibraryFootage(LibraryItem):
    length_s: float
    size: FrameSize
    fps: float
    has_audio: bool
    shows: tuple[str, ...] = ()
    graded: bool = False


@dataclass(frozen=True, kw_only=True)
class LibraryGraphic(LibraryItem):
    kind: GraphicKind
    alpha: bool
    size: FrameSize
    # The text slots of a title template; a logo has none.
    fields: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class LibraryVoice:
    id: str
    character: str
    profile: str
    origin: VoiceOrigin
    embedding: KeptFile | None = None
    reference_line: KeptFile | None = None
    made_by: str | None = None


def _size(fields: Fields) -> FrameSize:
    return FrameSize(width=fields.whole("width"), height=fields.whole("height"))


def read_music(fields: Fields) -> LibraryMusic:
    return LibraryMusic(
        id=fields.text("id"),
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        made_by=fields.maybe_text("made_by"),
        role=fields.choice("role", MusicRole),
        length_s=fields.seconds("length_s"),
        loudness_lufs=fields.number("loudness_lufs"),
        rights=fields.maybe_text("rights"),
    )


def read_sound(fields: Fields) -> LibrarySound:
    return LibrarySound(
        id=fields.text("id"),
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        made_by=fields.maybe_text("made_by"),
        kind=fields.choice("kind", SoundKind),
        length_s=fields.seconds("length_s"),
        place=fields.maybe_text("place"),
    )


def read_footage(fields: Fields) -> LibraryFootage:
    return LibraryFootage(
        id=fields.text("id"),
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        made_by=fields.maybe_text("made_by"),
        length_s=fields.seconds("length_s"),
        size=fields.item("size", _size),
        fps=fields.number("fps"),
        has_audio=fields.flag("has_audio"),
        shows=fields.texts("shows"),
        graded=fields.maybe_flag("graded") is True,
    )


def read_graphic(fields: Fields) -> LibraryGraphic:
    return LibraryGraphic(
        id=fields.text("id"),
        file=fields.text("file"),
        sha256=fields.text("sha256"),
        made_by=fields.maybe_text("made_by"),
        kind=fields.choice("kind", GraphicKind),
        alpha=fields.flag("alpha"),
        size=fields.item("size", _size),
        fields=fields.texts("fields"),
    )


def read_voice(fields: Fields) -> LibraryVoice:
    return LibraryVoice(
        id=fields.text("id"),
        character=fields.text("character"),
        profile=fields.text("profile"),
        origin=fields.choice("origin", VoiceOrigin),
        embedding=fields.maybe_item("embedding", read_kept_file),
        reference_line=fields.maybe_item("reference_line", read_kept_file),
        made_by=fields.maybe_text("made_by"),
    )
