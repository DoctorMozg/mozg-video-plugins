"""The series bible as dramakit reads it: identity, world, subjects, library and running canon."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType
from typing import ClassVar, Final, Generic, Protocol, TypeVar

from dramakit.package import (
    Character,
    EpisodeRange,
    Location,
    Prop,
    StateChanges,
    StorySpan,
    StoryTime,
)
from dramakit.package_terms import FactKind, Inserts, LoopWeight, Palette, StyleFamily, TextMode
from dramakit.place_view import PlaceView
from dramakit.series_items import (
    LibraryFootage,
    LibraryGraphic,
    LibraryItem,
    LibraryMusic,
    LibrarySound,
    LibraryVoice,
)
from dramakit.series_terms import (
    CastStatus,
    Continuity,
    EpisodeStatus,
    FactSource,
    LookKind,
    SeriesKind,
    SubjectKind,
    ThingStatus,
)

Standing = TypeVar("Standing", CastStatus, ThingStatus)


@dataclass(frozen=True, kw_only=True)
class FileRecord:
    """A file the bible names, relative to the bible's folder, with the sha256 of its bytes."""

    file: str
    sha256: str


def changes_told(changes: StateChanges) -> tuple[tuple[str, str], ...]:
    """What a state changes, as (name, text) pairs in the order the contract lists them."""
    pairs = (
        ("outfit", changes.outfit),
        ("hair", changes.hair),
        ("base_expression", changes.base_expression),
        ("build", changes.build),
        ("marks", changes.marks),
        ("condition", changes.condition),
        ("drops", ", ".join(changes.drops)),
    )
    return tuple((name, value) for name, value in pairs if value)


@dataclass(frozen=True, kw_only=True)
class TrackedLevel:
    state: str
    level: int


@dataclass(frozen=True, kw_only=True)
class SubjectState:
    """A look or condition of a subject from a story time on; a plate shows one."""

    id: str
    from_story_time: StoryTime
    # The moment the state ends, itself excluded; None when only a later state ends it.
    until: StoryTime | None = None
    episode: int | None = None
    parent: str | None = None
    changes: StateChanges | None = None
    tracked: tuple[TrackedLevel, ...] = ()
    reason: str | None = None


@dataclass(frozen=True, kw_only=True)
class StatusMark(Generic[Standing]):
    """Where a subject stands from a story time on, until a later mark or until its fact is
    superseded.
    """

    status: Standing
    from_story_time: StoryTime
    episode: int | None = None
    fact: str | None = None


@dataclass(frozen=True, kw_only=True)
class Consent:
    words: str
    recorded_at: str
    scope: str


@dataclass(frozen=True, kw_only=True)
class Person:
    """A real person a character is; without consent no plate of them is made or sent."""

    consent: Consent | None = None
    sources: tuple[FileRecord, ...] = ()


@dataclass(frozen=True, kw_only=True)
class SharedEntry:
    """The owning series of a borrowed character, pinned to that bible's bytes."""

    series_id: str
    bible: str
    id: str
    bible_sha: str


# The state a subject has that lists none: it as the bible gives it. A plate of it names this id.
IMPLICIT_STATE: Final = "base"


class SeriesSubject(Protocol):
    """A character, place or prop of the bible: what plates, states and facts name."""

    kind: ClassVar[SubjectKind]

    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def states(self) -> tuple[SubjectState, ...]: ...


def state_ids(subject: SeriesSubject) -> frozenset[str]:
    """The ids of the states a plate of the subject may name: its own, or the implicit one."""
    return frozenset(each.id for each in subject.states) or frozenset({IMPLICIT_STATE})


# The states and marks of a subject are held in story order, whatever order the file has.
@dataclass(frozen=True, kw_only=True)
class SeriesCharacter:
    kind: ClassVar[SubjectKind] = SubjectKind.CHARACTER

    character: Character
    states: tuple[SubjectState, ...] = ()
    status: tuple[StatusMark[CastStatus], ...] = ()
    person: Person | None = None
    shared: SharedEntry | None = None

    @property
    def id(self) -> str:
        return self.character.id

    @property
    def name(self) -> str:
        return self.character.name


@dataclass(frozen=True, kw_only=True)
class SeriesPlace:
    kind: ClassVar[SubjectKind] = SubjectKind.PLACE

    place: Location
    states: tuple[SubjectState, ...] = ()
    status: tuple[StatusMark[ThingStatus], ...] = ()

    @property
    def id(self) -> str:
        return self.place.id

    @property
    def name(self) -> str:
        return self.place.name


@dataclass(frozen=True, kw_only=True)
class SeriesProp:
    kind: ClassVar[SubjectKind] = SubjectKind.PROP

    prop: Prop
    states: tuple[SubjectState, ...] = ()
    status: tuple[StatusMark[ThingStatus], ...] = ()

    @property
    def id(self) -> str:
        return self.prop.id

    @property
    def name(self) -> str:
        return self.prop.name


@dataclass(frozen=True, kw_only=True)
class Retirement:
    """Why a plate is out of use, and the plate that took its place, if one was recorded."""

    words: str
    replaced_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class Plate:
    id: str
    subject: str
    state: str
    view: str
    file: str
    sha256: str
    parent_plate: str | None = None
    made_by: str | None = None
    # The episode whose close starts the state; None for a plate of a state the bible has.
    pending_episode: int | None = None
    # On a plate of a place: the structured view it shows, beside the free text of `view`.
    place_view: PlaceView | None = None
    # A retired plate keeps its record, and no episode takes it.
    retired: Retirement | None = None

    @property
    def in_use(self) -> bool:
        return self.retired is None


@dataclass(frozen=True, kw_only=True)
class SeriesLook:
    file: str
    sha256: str
    kind: LookKind
    made_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class SeriesClip:
    """An intro or an outro, laid around the main line of every episode."""

    file: str
    sha256: str
    length_s: float
    made_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class Library:
    plates: tuple[Plate, ...] = ()
    look: SeriesLook | None = None
    intro: SeriesClip | None = None
    outro: SeriesClip | None = None
    music: tuple[LibraryMusic, ...] = ()
    sounds: tuple[LibrarySound, ...] = ()
    footage: tuple[LibraryFootage, ...] = ()
    graphics: tuple[LibraryGraphic, ...] = ()
    voices: tuple[LibraryVoice, ...] = ()

    @property
    def items(self) -> tuple[LibraryItem, ...]:
        """The kept files an episode names by id: music, sounds, footage and graphics."""
        return (*self.music, *self.sounds, *self.footage, *self.graphics)


@dataclass(frozen=True, kw_only=True)
class Episode:
    number: int
    status: EpisodeStatus
    title: str | None = None
    story_time: StorySpan | None = None
    folder: str | None = None
    package: FileRecord | None = None


@dataclass(frozen=True, kw_only=True)
class CanonFact:
    """One atomic fact of running canon; it holds from its story time until its successor's."""

    id: str
    subject: str
    subject_id: str | None = None
    kind: FactKind
    value: str
    object_id: str | None = None
    count: float | None = None
    story_time: StoryTime
    source: FactSource
    episode: int | None = None
    retcon: str | None = None
    superseded_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class Loop:
    id: str
    text: str
    weight: LoopWeight
    opened_in: int
    window: EpisodeRange
    closed_in: int | None = None


@dataclass(frozen=True, kw_only=True)
class Knower:
    who: str
    since: StoryTime


@dataclass(frozen=True, kw_only=True)
class Secret:
    id: str
    text: str
    known_by: tuple[Knower, ...] = ()
    revealed_in: int | None = None


@dataclass(frozen=True, kw_only=True)
class IronyGap:
    id: str
    text: str
    unaware: tuple[str, ...]
    secret: str | None = None
    reveal_in: int | None = None
    closed_in: int | None = None


@dataclass(frozen=True, kw_only=True)
class Payoff:
    id: str
    target: str
    setup_in: int
    buildup: str | None = None
    payoff: str
    due_in: int | None = None
    paid_in: int | None = None


@dataclass(frozen=True, kw_only=True)
class Event:
    id: str
    episode: int
    story_time: StoryTime
    summary: str
    facts: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Slot:
    """One episode of the rolling window, as planned."""

    episode: int
    purpose: str
    focus: str
    loops: tuple[str, ...] = ()
    secrets: tuple[str, ...] = ()
    payoffs: tuple[str, ...] = ()
    tension: int


@dataclass(frozen=True, kw_only=True)
class LogEntry:
    at: str
    command: str
    words: str


@dataclass(frozen=True, kw_only=True)
class Retcon:
    id: str
    # The write of the log, counted from 1, that holds the owner's words.
    log: int
    reason: str
    from_story_time: StoryTime
    episodes: tuple[int, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Ruling:
    id: str
    log: int
    rule: str
    episode: int
    path: str
    quote: str


@dataclass(frozen=True, kw_only=True)
class Edit:
    id: str
    log: int
    diff: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class RuntimeBand:
    min_s: float
    max_s: float


@dataclass(frozen=True, kw_only=True)
class LoudnessTarget:
    integrated_lufs: float
    true_peak_dbtp: float | None = None


@dataclass(frozen=True, kw_only=True)
class SeriesFormat:
    runtime_band: RuntimeBand
    family: str | None = None
    continuity: Continuity = Continuity.SERIAL
    # Each episode ends on a call to action that names the next episode of the series.
    next_card: bool = False
    structure_template: str | None = None
    platform: str
    aspect_ratio: str
    resolution: str | None = None
    # The answers an episode brief copies, so the owner is asked them once for the series.
    wordless: bool | None = None
    text_mode: TextMode | None = None
    youngest_viewer_age: int | None = None
    inserts: Inserts | None = None
    loudness_target: LoudnessTarget | None = None


@dataclass(frozen=True, kw_only=True)
class SeriesStyle:
    style_line: str
    palette: Palette = Palette.COLOUR
    style_family: StyleFamily | None = None


@dataclass(frozen=True, kw_only=True)
class WorldRule:
    id: str
    text: str
    since_episode: int | None = None
    exception: str | None = None


@dataclass(frozen=True, kw_only=True)
class Bible:
    series_id: str
    title: str
    kind: SeriesKind
    language: str
    premise: str
    endgame: str | None = None
    format: SeriesFormat
    style: SeriesStyle
    rules: tuple[WorldRule, ...] = ()
    cast: tuple[SeriesCharacter, ...] = ()
    places: tuple[SeriesPlace, ...] = ()
    props: tuple[SeriesProp, ...] = ()
    library: Library = Library()
    episodes: tuple[Episode, ...] = ()
    facts: tuple[CanonFact, ...] = ()
    loops: tuple[Loop, ...] = ()
    secrets: tuple[Secret, ...] = ()
    irony_gaps: tuple[IronyGap, ...] = ()
    payoffs: tuple[Payoff, ...] = ()
    events: tuple[Event, ...] = ()
    window: tuple[Slot, ...] = ()
    retcons: tuple[Retcon, ...] = ()
    rulings: tuple[Ruling, ...] = ()
    edits: tuple[Edit, ...] = ()
    log: tuple[LogEntry, ...]

    @cached_property
    def subjects(self) -> Mapping[str, SeriesSubject]:
        """Every character, place and prop by id; the loader keeps ids unique across the three."""
        everyone: tuple[SeriesSubject, ...] = (*self.cast, *self.places, *self.props)
        return MappingProxyType({subject.id: subject for subject in everyone})

    @cached_property
    def facts_by_id(self) -> Mapping[str, CanonFact]:
        return MappingProxyType({fact.id: fact for fact in self.facts})

    def character(self, character_id: str) -> SeriesCharacter | None:
        return next((each for each in self.cast if each.id == character_id), None)

    def episode(self, number: int) -> Episode | None:
        return next((each for each in self.episodes if each.number == number), None)
