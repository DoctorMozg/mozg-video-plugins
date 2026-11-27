"""The words the series-bible contract fixes that the production package does not already have."""

from __future__ import annotations

from enum import StrEnum


class SeriesKind(StrEnum):
    """What a series is made of: scripted and generated, cut from clips, or music videos."""

    FICTION = "fiction"
    FOOTAGE = "footage"
    MUSIC = "music"


class CastStatus(StrEnum):
    """Whether a character is in the story at a moment."""

    ACTIVE = "active"
    EXITED = "exited"
    DEAD = "dead"
    RECAST = "recast"


class ThingStatus(StrEnum):
    """Whether a place or a prop is there at a moment."""

    INTACT = "intact"
    DESTROYED = "destroyed"
    USED_UP = "used_up"


class EpisodeStatus(StrEnum):
    """How far an episode has come, from the window's plan to canon."""

    PLANNED = "planned"
    OPEN = "open"
    RELEASED = "released"
    CLOSED = "closed"


class FactSource(StrEnum):
    """What put a fact into canon."""

    BIBLE = "bible"
    EPISODE = "episode"
    RETCON = "retcon"


class LookKind(StrEnum):
    """The file the grade of a series is kept in."""

    LUT = "lut"
    DRX = "drx"


class SubjectKind(StrEnum):
    """Which list of the bible a subject is in; plates and facts name subjects of all three."""

    CHARACTER = "character"
    PLACE = "place"
    PROP = "prop"


class MusicRole(StrEnum):
    """What a piece of library music does: the returning tune, a hit on a turn, or a bed."""

    THEME = "theme"
    STING = "sting"
    BED = "bed"


class SoundKind(StrEnum):
    """A library sound is an effect or an ambience."""

    SFX = "sfx"
    AMBIENCE = "ambience"


class Continuity(StrEnum):
    """Whether episodes carry state to the next one."""

    SERIAL = "serial"
    STANDALONE = "standalone"


class VoiceOrigin(StrEnum):
    """How a library voice came to be; a clone of a real voice needs the person's consent."""

    DESIGNED = "designed"
    CLONED = "cloned"
    PRESET = "preset"


class GraphicKind(StrEnum):
    """A library graphic is a logo or a title template."""

    LOGO = "logo"
    TITLE_TEMPLATE = "title_template"
