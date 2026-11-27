"""The production package as the checks read it: every section of the contract, typed and frozen."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from functools import cached_property
from types import MappingProxyType

from dramakit.allowance import Allowance
from dramakit.findings import FixKind, Resolution, Severity, Status, Waiver
from dramakit.floor_plan import FloorPlan
from dramakit.keep_out import KeepOut
from dramakit.ordering import Layout
from dramakit.package_takes import Takes
from dramakit.package_terms import (
    REFUSED_FACINGS,
    TOWARD_THE_LENS,
    TURN_OF_FACING,
    AudioContent,
    CameraSide,
    CarriedBy,
    Criticality,
    CueKind,
    DeliveryMode,
    Engine,
    ExitStatus,
    Eyes,
    Face,
    Facing,
    FactKind,
    Fallback,
    FillKind,
    FirstFrameSource,
    Inserts,
    InsertSound,
    LightSide,
    LogoPosition,
    LoopWeight,
    MouthChart,
    Origin,
    OverlayKind,
    Palette,
    Premise,
    Provision,
    Register,
    Screen,
    ShotKey,
    SizeAxis,
    StateScope,
    StyleFamily,
    Technique,
    TextMode,
    Transition,
    Turn,
    View,
)
from dramakit.package_timeline import Timeline
from dramakit.place_view import PlaceView
from dramakit.rules import Mode


@dataclass(frozen=True, kw_only=True)
class SourceScript:
    file: str
    sha256: str


# The contract's bar when the brief gives none.
DEFAULT_BEATS_PER_BAR = 4


@dataclass(frozen=True, kw_only=True)
class SongSection:
    name: str
    start_s: float
    # A stretch of the file outside the bars of the song: padding, a pickup or the ring-out.
    silent: bool = False


@dataclass(frozen=True, kw_only=True)
class VocalStem:
    file: str
    sha256: str


@dataclass(frozen=True, kw_only=True)
class VocalSpan:
    """One stretch of the song where the voice sings, in seconds of the song."""

    from_s: float
    to_s: float


@dataclass(frozen=True, kw_only=True)
class LyricsFile:
    file: str
    sha256: str


@dataclass(frozen=True, kw_only=True)
class Song:
    file: str
    length_s: float
    sections: tuple[SongSection, ...] = ()
    bpm: float | None = None
    beats_per_bar: int = DEFAULT_BEATS_PER_BAR
    vocal_stem: VocalStem | None = None
    # None when nobody measured the song; an empty tuple is a song with no voice.
    vocal_activity: tuple[VocalSpan, ...] | None = None
    downbeats_s: tuple[float, ...] = ()
    # The strongest accents on the bar grid, as the song analysis ranked them; empty when none were.
    hits_s: tuple[float, ...] = ()
    lyrics_file: LyricsFile | None = None

    @property
    def bar_s(self) -> float | None:
        """The seconds of one bar, or None while the tempo is not given or is no tempo."""
        if self.bpm is None or self.bpm <= 0 or self.beats_per_bar < 1:
            return None
        return self.beats_per_bar * 60 / self.bpm


# Moments compare by day, then by order within the day.
@dataclass(frozen=True, kw_only=True, order=True)
class StoryTime:
    """A moment of the story's own time, which can differ from the order episodes come out in."""

    day: int
    # Absent in the file counts as 0, before any moment of the day given an order.
    order: int = 0


@dataclass(frozen=True, kw_only=True)
class StorySpan:
    start: StoryTime
    end: StoryTime


@dataclass(frozen=True, kw_only=True)
class SeriesLink:
    """The series a package is an episode of, and the bible as it was when the episode opened."""

    series_id: str
    episode: int
    bible: str
    story_time: StorySpan
    bible_sha: str


@dataclass(frozen=True, kw_only=True)
class CallToAction:
    """The one action an ad asks of the viewer, in the user's words, and where it points."""

    text: str
    link: str | None = None


@dataclass(frozen=True, kw_only=True)
class LegalLine:
    id: str
    text: str


@dataclass(frozen=True, kw_only=True)
class Brand:
    """The brand kit the user gave: the files are relative to the folder of the package file."""

    name: str
    logo: str | None = None
    colours: tuple[str, ...] = ()
    font: str | None = None
    # Padding around the drawn logo on each side, as a fraction of its height.
    clear_zone: float | None = None


@dataclass(frozen=True, kw_only=True)
class VersionAsk:
    """A cut-down asked for besides the master, and its length."""

    id: str
    runtime_s: float


@dataclass(frozen=True, kw_only=True)
class Brief:
    mode: Mode
    family: str
    runtime_s: float
    aspect_ratio: str
    resolution: str
    platform: str
    audience: str | None = None
    youngest_viewer_age: int | None = None
    idea: str | None = None
    outcome: str | None = None
    keywords: tuple[str, ...] = ()
    tone: str | None = None
    register: Register | None = None
    language: str
    style_line: str | None = None
    palette: Palette = Palette.COLOUR
    style_family: StyleFamily | None = None
    text_mode: TextMode
    wordless: bool = False
    inserts: Inserts = Inserts.KEY_MOMENTS
    structure_template: str | None = None
    generator_profile: str | None = None
    voice_profile: str | None = None
    image_profile: str | None = None
    music_profile: str | None = None
    source_script: SourceScript | None = None
    song: Song | None = None
    claims: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    allowances: tuple[Allowance, ...] = ()
    disclosure: str | None = None
    # The film's folder relative to the package file; the exports carry it to the other plugins.
    film_folder: str | None = None
    series: SeriesLink | None = None
    call_to_action: CallToAction | None = None
    legal: tuple[LegalLine, ...] = ()
    brand: Brand | None = None
    versions: tuple[VersionAsk, ...] = ()
    aspects: tuple[str, ...] = ()

    @property
    def is_wordless(self) -> bool:
        return self.wordless


@dataclass(frozen=True, kw_only=True)
class Beat:
    id: str
    start_s: float
    end_s: float
    function: str | None = None
    state_change: str | None = None
    carried_by: CarriedBy | None = None
    anchor: str | None = None
    act: int | None = None
    location_id: str | None = None
    plants: tuple[str, ...] = ()
    pays_off: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Fact:
    """One story fact a beat establishes, which later stages keep."""

    id: str
    beat_id: str
    subject: str
    subject_id: str | None = None
    kind: FactKind
    value: str
    superseded_by: str | None = None


@dataclass(frozen=True, kw_only=True)
class ScriptMap:
    format: str
    file: str
    sha256: str
    words: int | None = None
    beats: tuple[Beat, ...]
    facts: tuple[Fact, ...] = ()


@dataclass(frozen=True, kw_only=True)
class IdentityAnchors:
    sex: str | None = None
    age_range: str | None = None
    hair: str | None = None
    outfit: str | None = None
    base_expression: str | None = None
    build: str | None = None


@dataclass(frozen=True, kw_only=True)
class KeptFile:
    """A file named from the folder of the document that holds it, with the sha256 of its bytes."""

    file: str
    sha256: str


@dataclass(frozen=True, kw_only=True)
class CharacterVoice:
    profile: str | None = None
    voice_id: str | None = None
    description: str | None = None
    embedding: KeptFile | None = None
    reference_line: KeptFile | None = None


@dataclass(frozen=True, kw_only=True)
class Look:
    """Clothes a character changes into; the hair of the anchors holds unless the look sets it."""

    id: str
    outfit: str
    hair: str | None = None


@dataclass(frozen=True, kw_only=True)
class Rig:
    """The cutout puppet of a character in animated shots: its colours and mouth chart."""

    palette: tuple[str, ...] = ()
    mouths: MouthChart | None = None


@dataclass(frozen=True, kw_only=True)
class Character:
    id: str
    name: str
    role: str | None = None
    identity_anchors: IdentityAnchors | None = None
    silhouette_hook: str | None = None
    voice: CharacterVoice | None = None
    looks: tuple[Look, ...] = ()
    height_cm: float | None = None
    rig: Rig | None = None

    @property
    def has_height(self) -> bool:
        """Whether the package gives a standing height that a size can be measured against."""
        return self.height_cm is not None and self.height_cm > 0


@dataclass(frozen=True, kw_only=True)
class Light:
    """One source of light at a location and the side it comes from, as seen from camera side a."""

    source: str
    side: LightSide


@dataclass(frozen=True, kw_only=True)
class Location:
    id: str
    name: str
    spec: str | None = None
    time_of_day: str | None = None
    lighting: str | None = None
    light: tuple[Light, ...] = ()
    # The surface or support nearest the subject, which close shots name in place of `spec`.
    close_spec: str | None = None
    keep_out: tuple[KeepOut, ...] = ()
    floor_plan: FloorPlan | None = None


@dataclass(frozen=True, kw_only=True)
class Prop:
    id: str
    name: str
    spec: str | None = None
    independent: bool | None = None
    reason: str | None = None
    size_cm: float | None = None
    size_axis: SizeAxis | None = None
    product: bool = False

    @property
    def has_size(self) -> bool:
        """Whether the package gives a size and the axis it is measured along."""
        return self.size_cm is not None and self.size_cm > 0 and self.size_axis is not None


# The kinds of an asset that is the picture a take opens on and the one it closes on.
FIRST_FRAME_KIND = "first frame"
LAST_FRAME_KIND = "last frame"
# A given picture that only the plates naming it in depends_on are drawn from.
SOURCE_PHOTO_KIND = "source photo"
# The one picture that fixes a character's face: a signature photo or a faces sheet made from it.
IDENTITY_MASTER_KIND = "identity master"
# The picture of a piece of clothing that a look plate is drawn with, beside the identity master.
GARMENT_KIND = "garment"


@dataclass(frozen=True, kw_only=True)
class Asset:
    id: str
    kind: str
    subject_id: str | None = None
    brief: str | None = None
    priority: int | None = None
    depends_on: tuple[str, ...] = ()
    source: Provision
    file: str | None = None
    # A supplied file that a generator made, such as a plate kept from an earlier plan.
    generated: bool = False
    # The view of a character's face the picture shows; a plate of the whole figure has none.
    view: View | None = None
    # The plate of the series library a library asset is.
    plate_id: str | None = None
    # On a picture of a place: the view of it the picture shows.
    place_view: PlaceView | None = None

    @property
    def is_face_view(self) -> bool:
        """Whether the picture is one view of a character's face, sent beside the other pictures
        of the character only where a shot shows that view.
        """
        return self.view is not None

    @property
    def is_first_frame(self) -> bool:
        """Whether the picture opens a take: it is the first frame of the shots that name it, and
        no reference of any other shot. Kinds are free text, so case and spacing do not matter.
        """
        return self._has_kind(FIRST_FRAME_KIND)

    @property
    def is_last_frame(self) -> bool:
        """Whether the picture closes a take: it is the end image of the shot that names it."""
        return self._has_kind(LAST_FRAME_KIND)

    @property
    def is_frame(self) -> bool:
        """Whether the picture is a moment of a take, opening or closing it, and so no plate of a
        subject.
        """
        return self.is_first_frame or self.is_last_frame

    @property
    def is_source_photo(self) -> bool:
        """Whether the picture is the edit input of the plates that name it in depends_on and a
        reference of no shot, whatever subject it shows.
        """
        return self._has_kind(SOURCE_PHOTO_KIND)

    @property
    def is_identity_master(self) -> bool:
        """Whether the picture is the one that fixes the face of the character it names."""
        return self._has_kind(IDENTITY_MASTER_KIND)

    @property
    def is_garment(self) -> bool:
        """Whether the picture shows the clothes of a look and no face."""
        return self._has_kind(GARMENT_KIND)

    def _has_kind(self, wanted: str) -> bool:
        return " ".join(self.kind.lower().split()) == wanted


@dataclass(frozen=True, kw_only=True)
class Clip:
    id: str
    file: str
    duration_s: float
    fps: float | None = None
    has_audio: bool | None = None
    graded: bool | None = None
    transcript_ref: str | None = None
    tags: tuple[str, ...] = ()
    # The footage of the series library this clip is.
    library_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class Scene:
    id: str
    title: str | None = None
    location_id: str | None = None
    beat_ids: tuple[str, ...] = ()
    duration_s: float | None = None
    keep_out: tuple[KeepOut, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ShotFill:
    """A shot that plays right after `after` to cover `seconds` its kept picture lacks."""

    after: str
    kind: FillKind
    seconds: float


@dataclass(frozen=True, kw_only=True)
class Camera:
    size: str | None = None
    angle: str | None = None
    movement: str | None = None
    note: str | None = None
    # True when the cut depends on the camera standing still: an insert or a graphic over the
    # shot, a match cut, a split screen.
    hold_required: bool = False


@dataclass(frozen=True, kw_only=True)
class StagedSubject:
    id: str
    screen: Screen
    facing: Facing
    turn: Turn | None = None
    # Set for a character whose face the picture does not show; absent, the face is seen.
    face: Face | None = None
    # The mirror, glass or screen in which the picture shows this character on purpose.
    seen_in: str | None = None
    # Into the lens only for a shot that addresses the viewer; absent reads as off the lens.
    eyes: Eyes | None = None
    # The character or prop the eyes go to, just past the lens.
    looks_at: str | None = None

    def __post_init__(self) -> None:
        if self.turn is not None and REFUSED_FACINGS.get(self.turn) is self.facing:
            raise ValueError(
                f"the turn {self.turn.value!r} cannot go with the facing {self.facing.value!r}"
            )
        if self.eyes is Eyes.LENS and self.looks_at is not None:
            raise ValueError(
                f"{self.id} looks into the lens and at {self.looks_at!r}; it can do one of them"
            )
        if self.eyes is Eyes.LENS and self.turned not in TOWARD_THE_LENS:
            raise ValueError(
                f"{self.id} is turned {self.turned.value}, so its eyes cannot meet the lens"
            )
        if self.looks_at == self.id:
            raise ValueError(f"{self.id} cannot look at itself")

    @property
    def eyes_to_lens(self) -> bool:
        """Whether the face is seen and turned far enough toward the camera to meet the lens."""
        return self.face is None and self.turned in TOWARD_THE_LENS

    @property
    def turned(self) -> Turn:
        """The turn of the face: the one the staging names, else the one the facing implies."""
        return TURN_OF_FACING[self.facing] if self.turn is None else self.turn


@dataclass(frozen=True, kw_only=True)
class Staging:
    camera_side: CameraSide
    subjects: tuple[StagedSubject, ...]
    reason: str | None = None


@dataclass(frozen=True, kw_only=True)
class Position:
    """Where a subject is from the shot that holds the entry on, within its scene."""

    id: str
    at: str
    # The prop or the place view that holds the subject, such as the booth they stand in.
    by: str | None = None
    clears: bool = False


@dataclass(frozen=True, kw_only=True)
class TrackedState:
    id: str
    state: str
    level: int
    # Absent, the name of the state decides how far its level holds.
    scope: StateScope | None = None


@dataclass(frozen=True, kw_only=True)
class Animation:
    technique: Technique


@dataclass(frozen=True, kw_only=True)
class Shot:
    id: str
    scene_id: str
    order: int
    beat_id: str | None = None
    key: ShotKey | None = None
    planned_s: float
    transition: Transition | None = None
    origin: Origin
    clip_id: str | None = None
    in_s: float | None = None
    out_s: float | None = None
    take_s: int | None = None
    take_from: str | None = None
    song_sync: bool = False
    insert_over: str | None = None
    at_s: float | None = None
    insert_sound: InsertSound = InsertSound.UNDER
    fills: ShotFill | None = None
    base_sync: bool = False
    first_frame: str | None = None
    first_frame_source: FirstFrameSource | None = None
    last_frame: str | None = None
    place_view: str | None = None
    camera: Camera | None = None
    staging: Staging | None = None
    positions: tuple[Position, ...] = ()
    action: str | None = None
    start_state: str | None = None
    end_state: str | None = None
    tracked: tuple[TrackedState, ...] = ()
    causal_beats: tuple[str, ...] = ()
    characters: tuple[str, ...] = ()
    looks: tuple[str, ...] = ()
    props: tuple[str, ...] = ()
    audio_content: AudioContent
    # Seconds into the take where the event of a sync_sfx shot sounds.
    event_s: float | None = None
    speech_ref: str | None = None
    continuity_from: str | None = None
    criticality: Criticality
    fallback: Fallback
    risks: tuple[str, ...] = ()
    premise: tuple[Premise, ...] = ()
    keep_out: tuple[KeepOut, ...] = ()
    packshot: bool = False
    engine: Engine = Engine.FAL
    animation: Animation | None = None

    @property
    def is_insert(self) -> bool:
        """Whether the shot covers the picture of the shots under it and adds no time."""
        return self.insert_over is not None

    @property
    def is_reuse(self) -> bool:
        """Whether the shot shows a window of another shot's take and makes no request itself."""
        return self.take_from is not None

    @property
    def asked_s(self) -> float:
        """The length a generator is asked for when this shot makes a request: its take_s, else
        the seconds it plays.
        """
        return self.planned_s if self.take_s is None else self.take_s

    @property
    def take_sound(self) -> AudioContent:
        """The sound its take carries: none for an animated shot, since animkit renders silent."""
        return AudioContent.NONE if self.engine is Engine.ANIMATED else self.audio_content

    @property
    def on_fal(self) -> bool:
        """Whether a model on fal makes the take; animkit renders an animated shot's instead."""
        return self.origin is Origin.GENERATED and self.engine is Engine.FAL

    @property
    def makes_request(self) -> bool:
        """Whether a generator is asked for this shot's take, which a reuse is not."""
        return self.on_fal and self.take_from is None

    @property
    def is_performance(self) -> bool:
        """Whether a face performs against sound: the take is song-synced or lip-synced."""
        return self.song_sync or self.audio_content is AudioContent.SPEECH_LIPSYNC


@dataclass(frozen=True, kw_only=True)
class NarrationLine:
    id: str
    shot_id: str
    scene_id: str | None = None
    speaker_ref: str | None = None
    text: str
    tts_text: str | None = None
    delivery_mode: DeliveryMode
    est_duration_s: float | None = None
    # Seconds of the voiced file, read from the file; it wins over the estimate where both are set.
    measured_duration_s: float | None = None
    # Seconds into its shot at which the line starts; unset, it follows the line before it.
    start_s: float | None = None

    @property
    def spoken_field(self) -> str | None:
        """The field of the best known length: the measured one, else the estimate."""
        if self.measured_duration_s is not None:
            return "measured_duration_s"
        return None if self.est_duration_s is None else "est_duration_s"

    @property
    def spoken_s(self) -> float | None:
        return (
            self.measured_duration_s
            if self.measured_duration_s is not None
            else self.est_duration_s
        )


@dataclass(frozen=True, kw_only=True)
class TimeRange:
    start_s: float
    end_s: float


@dataclass(frozen=True, kw_only=True)
class AudioCue:
    id: str
    kind: CueKind
    shot_id: str | None = None
    range_s: TimeRange | None = None
    intent: str | None = None
    intensity: int | None = None
    duck_priority: int | None = None
    source: Provision | None = None
    file: str | None = None
    # The location whose ambience bed the cue is, laid under every scene there.
    bed: str | None = None
    # The music or sound of the series library the cue plays.
    library_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class OverlayTemplate:
    """The title template of the series library an overlay fills, and the slots after the first."""

    library_id: str
    fields: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True, kw_only=True)
class LogoFade:
    in_s: float | None = None
    out_s: float | None = None


@dataclass(frozen=True, kw_only=True)
class OverlayLogo:
    """The logo an overlay shows, of the series library or of the brand: where, how wide and how
    it fades."""

    # None for the brand's logo.
    library_id: str | None = None
    position: LogoPosition
    # The width of the logo as a fraction of the frame width.
    size: float
    fade: LogoFade | None = None
    brand: bool = False


@dataclass(frozen=True, kw_only=True)
class Overlay:
    id: str
    kind: OverlayKind
    # Empty for a logo, which shows a picture and no text.
    text: str = ""
    shot_id: str | None = None
    range_s: TimeRange | None = None
    rendered_in: str | None = None
    template: OverlayTemplate | None = None
    logo: OverlayLogo | None = None
    legal_id: str | None = None
    # The version the overlay belongs to alone; None for one of the master.
    version: str | None = None


@dataclass(frozen=True, kw_only=True)
class VersionShot:
    """A master shot a version keeps, with the stretch kept in seconds from the shot's start."""

    shot_id: str
    in_s: float | None = None
    out_s: float | None = None


@dataclass(frozen=True, kw_only=True)
class VersionCut:
    id: str
    shots: tuple[VersionShot, ...]


@dataclass(frozen=True, kw_only=True)
class RecordedFinding:
    """A finding the package already carries, from a reviewer or an earlier run."""

    rule: str
    tier: str | None = None
    severity: Severity | None = None
    message: str
    quote: str | None = None
    skill: str | None = None
    path: str | None = None
    fix_kind: FixKind | None = None
    suggested_fix: str | None = None
    status: Status | None = None
    refs: tuple[str, ...] = ()
    waiver: Waiver | None = None
    resolution: Resolution | None = None
    judged_sha256: str | None = None


@dataclass(frozen=True, kw_only=True)
class FactEstablished:
    fact: str
    at: str


@dataclass(frozen=True, kw_only=True)
class FactSuperseded:
    fact: str
    by: str
    at: str


@dataclass(frozen=True, kw_only=True)
class EpisodeRange:
    first: int
    last: int


@dataclass(frozen=True, kw_only=True)
class LoopOpened:
    loop: str
    text: str
    weight: LoopWeight
    window: EpisodeRange
    at: str


@dataclass(frozen=True, kw_only=True)
class LoopClosed:
    loop: str
    at: str


@dataclass(frozen=True, kw_only=True)
class SecretRevealed:
    secret: str
    # The characters who learn it with the audience; empty when only the audience does.
    to: tuple[str, ...] = ()
    at: str


@dataclass(frozen=True, kw_only=True)
class StateChanges:
    outfit: str | None = None
    hair: str | None = None
    base_expression: str | None = None
    build: str | None = None
    marks: str | None = None
    condition: str | None = None
    # Identity anchors the subject does not show in the state.
    drops: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class StateStarted:
    subject: str
    state: str
    parent: str | None = None
    changes: StateChanges | None = None
    until: StoryTime | None = None
    reason: str | None = None
    # The id of the asset of the package that shows the state.
    plate: str | None = None
    at: str


@dataclass(frozen=True, kw_only=True)
class SeriesExit:
    subject: str
    status: ExitStatus
    fact: str | None = None
    at: str


@dataclass(frozen=True, kw_only=True)
class SeriesReturn:
    subject: str
    fact: str | None = None
    at: str


@dataclass(frozen=True, kw_only=True)
class SeriesDelta:
    """What an episode changes in the canon of its series; the bible takes it when it closes."""

    facts_established: tuple[FactEstablished, ...] = ()
    facts_superseded: tuple[FactSuperseded, ...] = ()
    loops_opened: tuple[LoopOpened, ...] = ()
    loops_closed: tuple[LoopClosed, ...] = ()
    secrets_revealed: tuple[SecretRevealed, ...] = ()
    states_started: tuple[StateStarted, ...] = ()
    exits: tuple[SeriesExit, ...] = ()
    returns: tuple[SeriesReturn, ...] = ()


def _no_texts() -> Mapping[str, str]:
    return MappingProxyType({})


@dataclass(frozen=True, kw_only=True)
class Provenance:
    doctrine_hash: str | None = None
    profile_revs: Mapping[str, str] = field(default_factory=_no_texts)
    tool_versions: Mapping[str, str] = field(default_factory=_no_texts)
    input_hashes: Mapping[str, str] = field(default_factory=_no_texts)


@dataclass(frozen=True, kw_only=True)
class CanonStamp:
    """The bible and the script a canon round of the review judged, and when."""

    bible_sha: str
    script_sha256: str
    at: str


@dataclass(frozen=True, kw_only=True)
class OwnerNote:
    """What the owner said about a place, a scene or a shot, as said."""

    id: str
    at: str
    text: str
    place_id: str | None = None
    scene_id: str | None = None
    shot_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class Tail:
    findings: tuple[RecordedFinding, ...]
    provenance: Provenance
    canon: CanonStamp | None = None


@dataclass(frozen=True, kw_only=True)
class Package:
    contract_version: str
    package_id: str
    brief: Brief
    script: ScriptMap
    characters: tuple[Character, ...] = ()
    locations: tuple[Location, ...] = ()
    props: tuple[Prop, ...] = ()
    assets: tuple[Asset, ...] = ()
    footage: tuple[Clip, ...] = ()
    scenes: tuple[Scene, ...]
    shots: tuple[Shot, ...]
    narration: tuple[NarrationLine, ...] = ()
    audio_cues: tuple[AudioCue, ...] = ()
    overlays: tuple[Overlay, ...] = ()
    versions: tuple[VersionCut, ...] = ()
    series_delta: SeriesDelta | None = None
    tail: Tail
    owner_notes: tuple[OwnerNote, ...] = ()

    def beat(self, beat_id: str) -> Beat | None:
        return self._beats.get(beat_id)

    def character(self, character_id: str) -> Character | None:
        return self._characters.get(character_id)

    def clip(self, clip_id: str) -> Clip | None:
        return self._clips.get(clip_id)

    def location(self, location_id: str) -> Location | None:
        return self._locations.get(location_id)

    def identity_master(self, character_id: str) -> Asset | None:
        """The picture that fixes the face of a character; the first one when the package names
        several.
        """
        return next(
            (
                each
                for each in self.assets
                if each.is_identity_master and each.subject_id == character_id
            ),
            None,
        )

    def look(self, look_id: str) -> Look | None:
        return self._looks.get(look_id)

    def wearer(self, look_id: str) -> Character | None:
        """The character whose look this is."""
        return self._wearers.get(look_id)

    def look_in(self, shot: Shot, character_id: str) -> Look | None:
        """The look a shot names for a character, or None when the anchor outfit holds."""
        character = self.character(character_id)
        named = set(shot.looks)
        looks = () if character is None else character.looks
        return next((look for look in looks if look.id in named), None)

    def prop(self, prop_id: str) -> Prop | None:
        return self._props.get(prop_id)

    def scene(self, scene_id: str) -> Scene | None:
        return self._scenes.get(scene_id)

    def shot(self, shot_id: str) -> Shot | None:
        return self._shots.get(shot_id)

    def in_play_order(self) -> tuple[Shot, ...]:
        """Every shot, inserts included, in the order of their `order` numbers."""
        return tuple(sorted(self.shots, key=_play_order))

    @cached_property
    def timeline(self) -> Timeline:
        """Where each shot plays: the shots that are not inserts make the runtime."""
        return Timeline(self)

    @cached_property
    def takes(self) -> Takes:
        """The takes and windows of the shots, which is where a shot's clip is told."""
        return Takes(self)

    @cached_property
    def _beats(self) -> Mapping[str, Beat]:
        return {beat.id: beat for beat in self.script.beats}

    @cached_property
    def _characters(self) -> Mapping[str, Character]:
        return {character.id: character for character in self.characters}

    @cached_property
    def _clips(self) -> Mapping[str, Clip]:
        return {clip.id: clip for clip in self.footage}

    @cached_property
    def _locations(self) -> Mapping[str, Location]:
        return {location.id: location for location in self.locations}

    @cached_property
    def _looks(self) -> Mapping[str, Look]:
        return {look.id: look for character in self.characters for look in character.looks}

    @cached_property
    def _wearers(self) -> Mapping[str, Character]:
        return {look.id: each for each in self.characters for look in each.looks}

    @cached_property
    def _props(self) -> Mapping[str, Prop]:
        return {prop.id: prop for prop in self.props}

    @cached_property
    def _scenes(self) -> Mapping[str, Scene]:
        return {scene.id: scene for scene in self.scenes}

    @cached_property
    def _shots(self) -> Mapping[str, Shot]:
        return {shot.id: shot for shot in self.shots}


def _play_order(shot: Shot) -> int:
    return shot.order


def _names(section: type) -> tuple[str, ...]:
    return tuple(field.name for field in fields(section))


# Sections in document order, each with its fields in document order, for `in_reading_order`.
PACKAGE_LAYOUT: Layout = MappingProxyType(
    {
        "contract_version": (),
        "package_id": (),
        "brief": _names(Brief),
        "script": _names(ScriptMap),
        "characters": _names(Character),
        "locations": _names(Location),
        "props": _names(Prop),
        "assets": _names(Asset),
        "footage": _names(Clip),
        "scenes": _names(Scene),
        "shots": _names(Shot),
        "narration": _names(NarrationLine),
        "audio_cues": _names(AudioCue),
        "overlays": _names(Overlay),
        "versions": _names(VersionCut),
        "series_delta": _names(SeriesDelta),
        "tail": _names(Tail),
        "owner_notes": _names(OwnerNote),
    }
)
